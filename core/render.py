from __future__ import annotations

import logging
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from .models import Issue

PREVIEW_DPI = 300
logger = logging.getLogger(__name__)


def render_dxf(path: Path, issues: list[Issue], out_png: Path, doc=None) -> Path | None:
    """把 DXF 画成图片，红圈标出错误位置。

    doc 可传入已解析的 ezdxf 文档，避免为出预览图重复读取同一个文件。
    """
    fig = None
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
        width, height = fig.get_size_inches()
        if width > 0:
            fig.set_size_inches(8.0, 8.0 * height / width)
        # Keep the drawing background transparent so the QML preview canvas can
        # switch between light and dark surfaces without re-rendering the DXF.
        ax.set_facecolor("none")
        fig.patch.set_facecolor("none")
        ax.patch.set_alpha(0)
        fig.patch.set_alpha(0)
        for issue in issues:
            for x, y in issue.points[:50]:
                ax.plot(x, y, "o", ms=14, mfc="none", mec="red", mew=2)
        # PNG 供 QWidget 预览使用，300 DPI 能减少放大时的像素化。
        fig.savefig(out_png, dpi=PREVIEW_DPI, transparent=True)
        # 同时输出 SVG。SVG 使用同一张图和同一组问题标记，放大时保持线条和曲线清晰。
        # SVG 失败不影响已有的 PNG 预览，兼容旧环境中缺少 SVG 支持的情况。
        try:
            fig.savefig(out_png.with_suffix(".svg"), format="svg", transparent=True)
        except Exception:
            logger.warning("SVG 预览生成失败，将继续使用 PNG：%s", out_png,
                           exc_info=True)
        return out_png
    except Exception:
        return None
    finally:
        # 失败路径也要释放图形资源，避免常驻监控长期运行时积累 figure
        try:
            if fig is not None:
                plt.close(fig)
        except Exception:
            pass
