"""CPU unit tests. Prefer torch; numpy shim is only a no-PyTorch test fallback."""
import pathlib
import sys
import unittest
from types import SimpleNamespace as NS

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from bridge import inverse_rows, with_native_capture, runtime_step, wrap_hourglass_block, reset_hourglass

try:
    import torch
    TEST_BACKEND = "PyTorch CPU"
except ImportError:
    import numpy as np
    TEST_BACKEND = "NumPy tensor shim (not the ComfyUI runtime)"
    class T:
        def __init__(self, a): self.a=np.asarray(a)
        @property
        def shape(self): return self.a.shape
        @property
        def ndim(self): return self.a.ndim
        @property
        def device(self): return "cpu"
        def to(self, device=None,dtype=None): return T(self.a.astype(dtype)) if dtype is not None else self
        def reshape(self,*s): return T(self.a.reshape(*s))
        def new_empty(self,shape): return T(np.empty(shape,dtype=self.a.dtype))
        def copy_(self,other): self.a[...] = other.a
        def repeat_interleave(self,n): return T(np.repeat(self.a,n))
        def __getitem__(self,i): return T(self.a[i.a if isinstance(i,T) else i])
        def __setitem__(self,i,v): self.a[i.a if isinstance(i,T) else i]=v.a if isinstance(v,T) else v
        def __add__(self,v): return T(self.a+v)
        def __radd__(self,v): return T(v+self.a)
        def __lt__(self,v): return T(self.a<v)
        def any(self): return bool(self.a.any())
        def flatten(self): return T(self.a.flatten())
        def __float__(self): return float(self.a)
        def __len__(self): return len(self.a)
        def tolist(self): return self.a.tolist()
        def index_select(self,axis,idx): return T(np.take(self.a,idx.a,axis=axis))
    class Shim:
        long=np.int64
        def tensor(self,x): return T(x)
        def full(self,shape,fill,dtype=None,device=None): return T(np.full(shape,fill,dtype=dtype))
        def arange(self,*a,device=None): return T(np.arange(*a))
        def is_tensor(self,x): return isinstance(x,T)
    torch=Shim()

class Holder:
    def __init__(self, call):
        self.call=call
        self.slot=NS(holder=self,call=call)
        self.parts=[]
        self.total=13
    def capture(self, call, tap, feature):
        call.cursors[tap]=call.cursors.get(tap,0)+feature.shape[1]
        self.parts.extend(feature.tolist()[0])

def state(groups):
    return NS(va=2, fine=torch.tensor([[0]]*sum(len(g)*len(g[0]) for g in groups)),
              index=[torch.tensor(g) for g in groups],native=False)

class Tests(unittest.TestCase):
    def test_native_grid_reorders_mixed_groups(self):
        s=state([[[4],[0]],[[1,5]],[[2,3,6,7]]])
        rows=inverse_rows(s,6,10,torch)
        self.assertEqual(rows.tolist(),[0,1,3,4,5,5,2,4,5,5])
    def test_invalid_partition_rejected(self):
        s=state([[[0,0]],[[2,3]]])
        with self.assertRaises(RuntimeError):
            inverse_rows(s,4,6,torch)
    def test_same_count_reordered(self):
        s=state([[[2],[0],[1]]])
        self.assertEqual(inverse_rows(s,5,5,torch).tolist(),[0,1,3,4,2])
    def test_split_mlp_capture(self):
        s=state([[[4],[0]],[[1,5]],[[2,3,6,7]]])
        call=NS(unit=NS(layout=NS(tokens=10)),cursors={})
        holder=Holder(call)
        feature=torch.tensor([[[float(i)] for i in range(6)]])
        def forward(_):
            holder.capture(call,0,feature[:,:3])
            self.assertEqual(holder.parts,[])
            holder.capture(call,0,feature[:,3:])
        with_native_capture(holder,call,s,6,forward,{},3,torch)
        self.assertEqual(holder.parts,[[i] for i in [0,1,3,4,5,5,2,4,5,5]])
        self.assertEqual(call.cursors[0],10)

    def test_incomplete_mlp_capture(self):
        s=state([[[0]]])
        call=NS(unit=NS(layout=NS(tokens=3)),cursors={})
        holder=Holder(call)
        def forward(_):
            holder.capture(call,0,torch.tensor([[[0.],[1.]]]))
        with self.assertRaisesRegex(RuntimeError,"2 rows, expected 3"):
            with_native_capture(holder,call,s,3,forward,{},3,torch)
        self.assertNotIn("capture",holder.__dict__)

    def test_chunk_capture_and_restore(self):
        s=state([[[4],[0]],[[1,5]],[[2,3,6,7]]])
        call=NS(unit=NS(layout=NS(tokens=10)),cursors={})
        holder=Holder(call)
        feature=torch.tensor([[[float(i)] for i in range(6)]])
        def forward(_):
            holder.capture(call,0,feature)
            return "original output"
        out=with_native_capture(holder,call,s,6,forward,{},3,torch)
        self.assertEqual(out,"original output")
        self.assertEqual(holder.parts,[[i] for i in [0,1,3,4,5,5,2,4,5,5]])
        self.assertEqual(call.cursors[0],10)
        self.assertNotIn("capture",holder.__dict__)
    def test_restore_capture_on_error(self):
        s=state([[[0,1]]])
        call=NS(unit=NS(layout=NS(tokens=4)),cursors={})
        holder=Holder(call)
        def fail(_): raise ValueError("fail")
        with self.assertRaises(ValueError):
            with_native_capture(holder,call,s,3,fail,{},3,torch)
        self.assertNotIn("capture",holder.__dict__)
    def test_global_step_priority(self):
        self.assertEqual(runtime_step({},NS(call=NS(step=11),total=13)),(11,13))
        self.assertEqual(runtime_step({"sample_sigmas":torch.tensor([1.0,.5,0.0]),"sigmas":torch.tensor([.5])},None),(1,2))
    def test_guard_prevents_merge_whole_range(self):
        h=NS(begin=6,state=object(),plan=None,cells=None)
        counts={"eligible_calls":0,"native_calls":0,"adapted_blocks":0}
        holder=NS(call=NS(step=12),total=13)
        args={"layout":NS(signature=(1,5,48,84,0)), "mod_segments":[(0,1,0)],
              "transformer_options":{"liteca_cache":holder}}
        def merge(*a): raise AssertionError("must not merge")
        extra={"original_block":lambda a:"native"}
        f=wrap_hourglass_block(merge,h,6,1,2,4096,torch,counts)
        g=wrap_hourglass_block(merge,h,7,1,2,4096,torch,counts)
        self.assertEqual(f(args,extra),"native")
        self.assertEqual(g(args,extra),"native")
        self.assertIsNone(h.state)
        self.assertEqual(counts["native_calls"],1)
    def test_mask_guard(self):
        h=NS(begin=6,state=None,plan=None,cells=None)
        counts={"eligible_calls":0,"native_calls":0,"adapted_blocks":0}
        args={"layout":NS(signature=(1,5,48,84,0)), "mod_segments":[(0,1,torch.tensor([0]))],
              "transformer_options":{"liteca_cache":NS(call=NS(step=4),total=13)}}
        f=wrap_hourglass_block(lambda *a:"bad",h,6,1,2,4096,torch,counts)
        self.assertEqual(f(args,{"original_block":lambda a:"native"}),"native")
    def test_unwrapped_hourglass_only(self):
        h=NS(begin=6,state=None,plan=None,cells=None)
        counts={"eligible_calls":0,"native_calls":0,"adapted_blocks":0}
        args={"layout":NS(signature=(1,5,48,84,0)), "mod_segments":[(0,1,0)],
              "transformer_options":{"sample_sigmas":torch.tensor([1.0,.75,.5,.25,0.0]),"sigmas":torch.tensor([.5])}}
        f=wrap_hourglass_block(lambda *a:"hourglass",h,6,0,0,4096,torch,counts)
        self.assertEqual(f(args,{"original_block":lambda a:"native"}),"hourglass")
        self.assertEqual(counts["eligible_calls"],1)
    def test_nested_block_capture(self):
        h=NS(begin=6,state=None,plan=None,cells=None)
        counts={"eligible_calls":0,"native_calls":0,"adapted_blocks":0}
        call=NS(step=4,mode="full",capture=True,banks=True,check=None,
                unit=NS(layout=NS(tokens=6)),cursors={})
        holder=Holder(call)
        args={"layout":NS(signature=(1,5,48,84,0)), "mod_segments":[(0,1,0)],
              "transformer_options":{"liteca_cache":holder}}
        def previous(a,extra):
            h.state=state([[[2],[0]],[[1,3]]])
            return extra["original_block"]({"img":torch.tensor([[1],[2],[3],[4],[5]])})
        def original(inner):
            holder.capture(call,0,torch.tensor([[[i] for i in range(5)]]))
            return {"img":inner["img"],"sentinel":"preserved"}
        f=wrap_hourglass_block(previous,h,6,1,2,3,torch,counts)
        output=f(args,{"original_block":original})
        self.assertEqual(output["sentinel"],"preserved")
        self.assertEqual(holder.parts,[[0],[1],[3],[4],[2],[4]])
        self.assertEqual(call.cursors[0],6)
        self.assertEqual(counts["adapted_blocks"],1)
    def test_reset_clears_history(self):
        h=NS(state=1,plan=1,cells=1,faces=NS(score=1),detail=NS(x0=1),exited=True,remerge=True)
        counts={}
        reset_hourglass(h,counts)
        self.assertIsNone(h.state)
        self.assertIsNone(h.faces.score)
        self.assertIsNone(h.detail.x0)
        self.assertFalse(h.exited)
        self.assertEqual(counts["adapted_blocks"],0)

if __name__=="__main__":
    print("Backend:",TEST_BACKEND)
    unittest.main(verbosity=2)
