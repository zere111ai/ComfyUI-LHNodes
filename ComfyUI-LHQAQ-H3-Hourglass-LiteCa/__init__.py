"""LHQAQ H3: experimental Hourglass/LiteCa native-grid capture adapter."""
from .bridge import LHQAQH3HourglassLiteCa

NODE_CLASS_MAPPINGS = {"LHQAQH3HourglassLiteCa": LHQAQH3HourglassLiteCa}
NODE_DISPLAY_NAME_MAPPINGS = {"LHQAQH3HourglassLiteCa": "LHQAQ H3 Hourglass · LiteCa Bridge"}
__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS"]
