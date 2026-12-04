from __future__ import annotations

import logging
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from .models import Issue

PREVIEW_DPI = 300
PREVIEW_FIGURE_BASE = 8.0
PREVIEW_FIGURE_MIN = 4.0
PREVIEW_FIGURE_MAX = 16.0
logger = logging.getLogger(__name__)


def _figure_size(doc) -> tuple[float, float]:
    """按图形外接框设置画布比例，避免细长图形被压缩成低清缩略图。"""
    try:
        from ezdxf import bbox as ezbbox

        extents = ezbbox.extents(doc.modelspace(), fast=False)
        if not extents.has_data:
            raise ValueError("图形没有边界")
        width = float(extents.extmax.x - extents.extmin.x)
        height = float(extents.extmax.y - extents.extmin.y)
        if width <= 0 or height <= 0:
            raise ValueError("图形边界无效")
        aspect = width / height
        if aspect >= 1.0:
            return PREVIEW_FIGURE_BASE, max(
                PREVIEW_FIGURE_MIN,
                min(PREVIEW_FIGURE_MAX, PREVIEW_FIGURE_BASE / aspect),
            )
        return max(
            PREVIEW_FIGURE_MIN,
            min(PREVIEW_FIGURE_MAX, PREVIEW_FIGURE_BASE * aspect),
        ), PREVIEW_FIGURE_BASE
    except ValueError:
        return PREVIEW_FIGURE_BASE, PREVIEW_FIGURE_BASE
    except Exception:
        logger.exception("读取预览图边界失败")
        return PREVIEW_FIGURE_BASE, PREVIEW_FIGURE_BASE


def render_dxf(path: Path, issues: list[Issue], out_png: Path, doc=None, emit_svg: bool = False) -> Path | None:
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
        fig = plt.figure(figsize=_figure_size(doc))
        ax = fig.add_axes([0, 0, 1, 1])
        ctx = RenderContext(doc)
        backend = MatplotlibBackend(ax)
        Frontend(ctx, backend).draw_layout(doc.modelspace(), finalize=True)
        # Keep the drawing background transparent so the QML preview canvas can
        # switch between light and dark surfaces without re-rendering the DXF.
        ax.set_facecolor("none")
        fig.patch.set_facecolor("none")
        ax.patch.set_alpha(0)
        fig.patch.set_alpha(0)
        for issue in issues:
            for x, y in issue.points[:50]:
                ax.plot(x, y, "o", ms=14, mfc="none", mec="red", mew=2)
        # PNG 作为栅格回退预览，300 DPI 能减少放大时的像素化。
        fig.savefig(out_png, dpi=PREVIEW_DPI, transparent=True)
        if emit_svg:
            try:
                fig.savefig(out_png.with_suffix(".svg"), format="svg", transparent=True)
            except Exception:
                logger.exception("SVG 预览生成失败，将继续使用 PNG：%s", out_png)
        return out_png
    except Exception:
        logger.exception("DXF 预览生成失败：%s", path)
        return None
    finally:
        # 失败路径也要释放图形资源，避免常驻监控长期运行时积累 figure
        try:
            if fig is not None:
                plt.close(fig)
        except Exception:
            logger.exception("释放预览图失败")
