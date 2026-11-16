from __future__ import annotations

from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from .models import Issue


def render_dxf(path: Path, issues: list[Issue], out_png: Path, doc=None) -> Path | None:
    """把 DXF 画成图片，红圈标出错误位置。

    doc 可传入已解析的 ezdxf 文档，避免为出预览图重复读取同一个文件。
    """
    try:
        import ezdxf
        from ezdxf.addons.drawing import RenderContext, Frontend
        from ezdxf.addons.drawing.matplotlib import MatplotlibBackend

        if doc is None:
            doc = ezdxf.readfile(str(path))
        fig = plt.figure(figsize=(8, 8))
        ax = fig.add_axes([0, 0, 1, 1])
        ctx = RenderContext(doc)
        backend = MatplotlibBackend(ax)
        Frontend(ctx, backend).draw_layout(doc.modelspace(), finalize=True)
        ax.set_facecolor("white")
        fig.patch.set_facecolor("white")
        for issue in issues:
            for x, y in issue.points[:50]:
                ax.plot(x, y, "o", ms=14, mfc="none", mec="red", mew=2)
        fig.savefig(out_png, dpi=110, facecolor="white")
        plt.close(fig)
        return out_png
    except Exception:
        return None
