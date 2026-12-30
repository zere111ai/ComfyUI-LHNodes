"""Use upstream Hourglass, then adapt WAS LiteCa's captured features to native rows.

Experimental adapter for Hourglass 1.2.1 and WASasquatch/liteca-comfyui
511ca8dc2724b7faf4abea230f5999841fdca179. No global monkeypatch or model weight
change. Install this node BEFORE LiteCaFeatureCache and AFTER LoRA/SigmaShift.
"""
from __future__ import annotations

import inspect
import logging
import math

log = logging.getLogger("LHQAQ.HourglassLiteCa")
LITECA_KEY = "liteca_cache"
_MISSING = object()


def inverse_rows(state, compact_tokens, native_tokens, torch):
    """Map a native row to its source compact row, preserving prefix and order."""
    va = int(state.va)
    count = int(state.fine.shape[0])
    if va < 0 or va + count != native_tokens or va >= compact_tokens:
        raise RuntimeError("LHQAQ bridge: incompatible Hourglass/LiteCa sequence layout.")
    dev = state.fine.device
    inverse = torch.full((native_tokens,), -1, dtype=torch.long, device=dev)
    inverse[:va] = torch.arange(va, device=dev)
    offset, assigned = va, 0
    for group in state.index:
        cells = group.to(device=dev, dtype=torch.long)
        if cells.ndim != 2 or cells.shape[1] not in (1, 2, 4):
            raise RuntimeError("LHQAQ bridge: unsupported token grouping.")
        n, width = cells.shape
        if n == 0:
            continue
        inverse[va + cells.reshape(-1)] = torch.arange(
            offset, offset + n, device=dev
        ).repeat_interleave(width)
        assigned += int(n * width)
        offset += int(n)
    if offset != compact_tokens or assigned != count or bool((inverse < 0).any()):
        raise RuntimeError("LHQAQ bridge: Hourglass groups do not partition the native video.")
    return inverse


def with_native_capture(holder, call, state, compact_tokens, original, inner, chunk_rows, torch):
    """Feed the existing LiteCa collector native-ordered chunks; never alter model output."""
    if getattr(holder.slot, "holder", None) is not holder or holder.slot.call is not call:
        raise RuntimeError("LHQAQ bridge: unexpected LiteCa hook owner; check versions.")
    native_tokens = int(call.unit.layout.tokens)
    if compact_tokens == native_tokens and state is None:
        return original(inner)
    if state is None or getattr(state, "native", False):
        raise RuntimeError("LHQAQ bridge: missing Hourglass grouping at compact block.")
    inverse = getattr(state, "_lhqaq_inverse", None)
    if inverse is None:
        inverse = inverse_rows(state, compact_tokens, native_tokens, torch)
        state._lhqaq_inverse = inverse
    if int(inverse.shape[0]) != native_tokens:
        raise RuntimeError("LHQAQ bridge: stale token mapping.")
    capture = holder.capture
    old = holder.__dict__.get("capture", _MISSING)
    pending = {}

    def native_capture(active_call, tap, feature):
        if active_call is not call:
            raise RuntimeError("LHQAQ bridge: simultaneous LiteCa capture is unsupported.")
        if feature.ndim != 3 or active_call.cursors.get(tap, 0) != 0:
            raise RuntimeError(f"LHQAQ bridge: invalid capture for tap {tap}, shape {feature.shape}.")
        # H3 splits long MLP inputs. A native row can reference either half.
        if feature.shape[1] != compact_tokens or tap in pending:
            buffer, start = pending.pop(tap, (None, 0))
            stop = start + feature.shape[1]
            if stop > compact_tokens:
                raise RuntimeError(f"LHQAQ bridge: tap {tap} produced {stop} rows, expected {compact_tokens}.")
            if buffer is None:
                buffer = feature.new_empty((feature.shape[0], compact_tokens, feature.shape[2]))
            buffer[:, start:stop].copy_(feature)
            if stop < compact_tokens:
                pending[tap] = buffer, stop
                return
            feature = buffer
        # Even with equal token counts a group plan can reorder rows. Always
        # apply the inverse when Hourglass supplied a grouping.
        rows = inverse.to(feature.device)
        for offset in range(0, native_tokens, chunk_rows):
            expanded = feature.index_select(1, rows[offset:offset + chunk_rows])
            capture(active_call, tap, expanded)

    holder.capture = native_capture
    try:
        result = original(inner)
        if pending:
            tap, (_, count) = next(iter(pending.items()))
            raise RuntimeError(f"LHQAQ bridge: tap {tap} produced {count} rows, expected {compact_tokens}.")
        return result
    finally:
        if old is _MISSING:
            del holder.capture
        else:
            holder.capture = old


def runtime_step(opts, holder):
    """Use LiteCa's run-global position when available, else ComfyUI's sigmas."""
    call = getattr(holder, "call", None)
    if call is not None and getattr(holder, "total", 0):
        return int(call.step), int(holder.total)
    sigmas = getattr(holder, "sigmas", None) if holder is not None else None
    if sigmas is None or len(sigmas) < 2:
        sigmas = opts.get("sample_sigmas")
    sigma = opts.get("sigmas")
    if sigmas is None or sigma is None or len(sigmas) < 2:
        return None
    current = float(sigma.flatten()[0])
    values = [float(v) for v in sigmas]
    total = len(values) - 1
    for i, (high, low) in enumerate(zip(values, values[1:])):
        if math.isclose(current, high, rel_tol=1e-6, abs_tol=1e-7):
            return i, total
        if high > current > low:
            return i, total
    if math.isclose(current, values[-1], rel_tol=1e-6, abs_tol=1e-7):
        return total - 1, total
    return None


def wrap_hourglass_block(previous, hourglass, index, head, tail, chunk_rows, torch, counters):
    def bridge(args, extra):
        opts = args.get("transformer_options") or {}
        holder = opts.get(LITECA_KEY)
        layout = args["layout"]
        _, _, height, width, _ = layout.signature
        masked = torch.is_tensor(args["mod_segments"][-1][2])
        incompatible = height % 4 != 0 or width % 4 != 0 or masked
        step = runtime_step(opts, holder) if index == hourglass.begin else None
        if index == hourglass.begin:
            # The guard is decided at the beginning of the range, never
            # reconsidered midway through a compressed sequence.
            native = incompatible or (step is None and (head > 0 or tail > 0))
            if step is not None:
                native = native or step[0] < head or step[0] >= step[1] - tail
            counters["native_guard"] = bool(native)
            if native:
                hourglass.state = None
                hourglass.plan = None
                hourglass.cells = None
                if incompatible and not counters.get("warned"):
                    log.warning("Hourglass bypassed: expected multiples of 64 and no video denoise mask.")
                    counters["warned"] = True
                if step is None and (head > 0 or tail > 0) and not counters.get("schedule_warned"):
                    log.warning("Hourglass bypassed: no readable sampling schedule for native-step guards. Set both guards to 0 only for an explicit test.")
                    counters["schedule_warned"] = True
                counters["native_calls"] += 1
            else:
                counters["eligible_calls"] += 1
        if counters.get("native_guard"):
            return extra["original_block"](args)

        call = getattr(holder, "call", None)
        if call is None or call.mode == "skip" or not call.capture or (
            call.banks is None and call.check is None
        ):
            return previous(args, extra)
        original = extra["original_block"]

        def capture_in_native_order(inner):
            state = hourglass.state
            # On an uncompressed or audio-transition block the normal hook
            # already sees the correct native order.
            if state is None or getattr(state, "native", False):
                return original(inner)
            compact = int(inner["img"].shape[0])
            counters["adapted_blocks"] += 1
            return with_native_capture(holder, call, state, compact, original, inner, chunk_rows, torch)

        return previous(args, {**extra, "original_block": capture_in_native_order})

    return bridge


def reset_hourglass(hourglass, counters):
    for key in ("native_calls", "eligible_calls", "adapted_blocks"):
        counters[key] = 0
    counters["native_guard"] = False
    counters["warned"] = False
    counters["schedule_warned"] = False
    for name in ("state", "plan", "cells"):
        setattr(hourglass, name, None)
    hourglass.exited = hourglass.remerge = False
    if hourglass.faces is not None:
        hourglass.faces.score = None
    if hourglass.detail is not None:
        hourglass.detail.x0 = None


class LHQAQH3HourglassLiteCa:
    DESCRIPTION = (
        "Experimental Hourglass + WAS LiteCa adapter. Put after all LoRAs/SigmaShift, "
        "before LiteCaFeatureCache. Switch enabled off for the LiteCa baseline. "
        "Keeps native step guards and expands only cached module features into original rows. "
        "Unsupported mask/resolution bypasses Hourglass; does not change model weights."
    )
    CATEGORY = "LHQAQ/H3"
    RETURN_TYPES = ("MODEL",)
    FUNCTION = "patch"

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {
            "model": ("MODEL",),
            "enabled": ("BOOLEAN", {"default": True}),
            "first_blocks": ("INT", {"default": 6, "min": 4, "max": 30}),
            "last_blocks": ("INT", {"default": 20, "min": 8, "max": 40}),
            "face_percent": ("FLOAT", {"default": 10.0, "min": 0.0, "max": 100.0, "step": 1.0}),
            "adaptive_percent": ("FLOAT", {"default": 20.0, "min": 1.0, "max": 100.0, "step": 1.0}),
            "hierarchical": ("BOOLEAN", {"default": True}),
            "temporal_protection": ("FLOAT", {"default": 0.2, "min": 0.0, "max": 1.0, "step": 0.05}),
            "temporal_consistency": ("FLOAT", {"default": 0.3, "min": 0.0, "max": 1.0, "step": 0.05}),
            "start_sigma": ("FLOAT", {"default": 1.0, "min": 0.0, "max": 1.0, "step": 0.01}),
            "end_sigma": ("FLOAT", {"default": 0.0, "min": 0.0, "max": 1.0, "step": 0.01}),
            "native_head_steps": ("INT", {"default": 1, "min": 0, "max": 50}),
            "native_tail_steps": ("INT", {"default": 2, "min": 0, "max": 50}),
            "capture_chunk_rows": ("INT", {"default": 4096, "min": 512, "max": 16384, "step": 512}),
        }}

    def patch(self, model, enabled, first_blocks, last_blocks, face_percent, adaptive_percent,
              hierarchical, temporal_protection, temporal_consistency, start_sigma, end_sigma,
              native_head_steps, native_tail_steps, capture_chunk_rows):
        if not enabled or first_blocks + last_blocks >= 50:
            return (model,)
        if start_sigma < end_sigma or face_percent > adaptive_percent:
            raise ValueError("LHQAQ bridge: require start_sigma >= end_sigma and face_percent <= adaptive_percent.")
        import torch
        import nodes
        import comfy.patcher_extension as extension

        opts = model.model_options.get("transformer_options", {})
        if LITECA_KEY in opts or "was_liteca" in opts:
            raise ValueError("LHQAQ bridge must be BEFORE LiteCaFeatureCache, not after it.")
        hg_cls = nodes.NODE_CLASS_MAPPINGS.get("MiniMaxH3TokenHourglass")
        if hg_cls is None:
            raise RuntimeError("MiniMaxH3TokenHourglass is not registered. Install ComfyUI-H3-Hourglass 1.2.1 and ComfyUI-LHQAQ-H3-Hourglass-LiteCa in separate custom_nodes folders, then restart ComfyUI.")
        if opts.get("patches_replace", {}).get("dit"):
            raise ValueError("LHQAQ bridge requires no earlier block-replacement patch (e.g. BSA).")
        # Pin the conservative subset of upstream options. DetailMemory and
        # detail_gain != 1 would add corrections not represented by module taps.
        patched, = hg_cls().patch(
            model=model, first_blocks=first_blocks, last_blocks=last_blocks,
            start_sigma=start_sigma, end_sigma=end_sigma, keep_norm=False,
            detail_percent=0.0, face_percent=face_percent, native_every=0,
            size_bias=0.0, light_blocks=0, adaptive_percent=adaptive_percent,
            hierarchical=hierarchical, preserve_audio=0,
            temporal_protection=temporal_protection, temporal_consistency=temporal_consistency,
            dynamic=False, early_exit=False, opening_budget=0.0, finishing_budget=0.0,
            detail_gain=1.0, live_metrics=False,
        )
        replacements = patched.model_options["transformer_options"]["patches_replace"]["dit"]
        expected = range(first_blocks, 50-last_blocks)
        counters = {}
        hourglass = None
        originals = []
        for i in expected:
            previous = replacements.get(("double_block", i))
            if previous is None:
                raise RuntimeError("LHQAQ bridge: unsupported upstream block registration.")
            owner = inspect.getclosurevars(previous).nonlocals.get("self")
            if owner is None or type(owner).__name__ != "Hourglass" or (
                hourglass is not None and owner is not hourglass
            ):
                raise RuntimeError("LHQAQ bridge: unsupported upstream Hourglass version; pin 1.2.1.")
            hourglass = owner
            originals.append((i, previous))
        if hourglass is None or len(hourglass.dm.blocks) != 50 or hourglass.merge_at != first_blocks:
            raise RuntimeError("LHQAQ bridge: expected a native 50-block H3 and ordinary static merge.")
        reset_hourglass(hourglass, counters)
        for index, previous in originals:
            patched.set_model_patch_replace(
                wrap_hourglass_block(previous, hourglass, index, native_head_steps,
                                     native_tail_steps, capture_chunk_rows, torch, counters),
                "dit", "double_block", index,
            )

        def sample_run(executor, *args, **kwargs):
            reset_hourglass(hourglass, counters)
            try:
                return executor(*args, **kwargs)
            finally:
                log.info("H3 Hourglass bridge: eligible forwards=%d, native guarded forwards=%d, "
                         "LiteCa remapped blocks=%d (zero is expected with LiteCa bypassed).",
                         counters["eligible_calls"], counters["native_calls"], counters["adapted_blocks"])
                reset_hourglass(hourglass, counters)

        patched.add_wrapper_with_key(extension.WrappersMP.OUTER_SAMPLE,
                                     "lhqaq_hourglass_liteca_run", sample_run)
        return (patched,)
