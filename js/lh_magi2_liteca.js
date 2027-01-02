import { app } from "../../scripts/app.js";

let presets;
function syncMode(node) {
    const mode = node.widgets.find(w => w.name === "mode")?.value;
    const preset = presets[mode];
    for (const widget of node.widgets) {
        if (widget.name === "mode") continue;
        widget.disabled = !!preset || mode === "关闭";
        if (preset && Object.hasOwn(preset, widget.name)) widget.value = preset[widget.name];
    }
    node.setDirtyCanvas(true, true);
}

app.registerExtension({
    name: "LH.MAGI2.LiteCa",
    beforeRegisterNodeDef(nodeType, data) {
        if (data.name !== "LHMAGI2LiteCa") return;
        presets = data.input.required.mode[1].lh_presets;
        const changed = nodeType.prototype.onWidgetChanged;
        nodeType.prototype.onWidgetChanged = function (name, ...args) {
            const result = changed?.call(this, name, ...args);
            if (name === "mode") syncMode(this);
            return result;
        };
    },
    loadedGraphNode(node) {
        if (node.comfyClass === "LHMAGI2LiteCa") syncMode(node);
    },
});
