"""使用高精度 SVG + rsvg-convert + iconutil 生成 6 款“浮冰 + 阅读器”意象高清 FloeScholar macOS 图标。"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

VARIANTS: dict[str, dict[str, str]] = {
    "v1_floe_book": {
        "title": "01 · 极光浮冰 · 展开书卷（当前默认）",
        "desc": "深海夜蓝底板上的多面浮冰托起晶莹双栏书卷与北极光流光",
    },
    "v2_bilingual_floes": {
        "title": "02 · 双栏冰川 · 极光之桥",
        "desc": "并排悬浮的左右双栏冰排与中央极光高亮桥，呼应双栏同步对照阅读",
    },
    "v3_prism_bookmark": {
        "title": "03 · 冰山棱镜 · 智识书签",
        "desc": "透光冰晶斜切立式典籍配发光书签与四芒北极星，凌厉现代",
    },
    "v4_arctic_daylight": {
        "title": "04 · 极昼琉璃 · 冰白清透",
        "desc": "冰川白与浅青琉璃底板上的深蓝浮冰托举双页，清爽适合浅色桌面",
    },
    "v5_polar_compass": {
        "title": "05 · 破冰航标 · 学者罗盘",
        "desc": "裂纹冰海与展开典籍上方悬浮冰晶罗盘星针，寓意学术导航求真",
    },
    "v6_minimal_origami": {
        "title": "06 · 曜石极简 · 折纸冰峰",
        "desc": "高识别度对称折纸切面，将浮冰山峰与倒影书页融为单一极简图腾",
    },
}

COMMON_DEFS = """
    <clipPath id="squircle">
      <rect x="92" y="92" width="840" height="840" rx="190" ry="190" />
    </clipPath>
    <filter id="softShadow" x="-25%" y="-25%" width="150%" height="150%">
      <feGaussianBlur in="SourceAlpha" stdDeviation="16" />
      <feOffset dx="0" dy="14" result="offsetblur" />
      <feComponentTransfer>
        <feFuncA type="linear" slope="0.42" />
      </feComponentTransfer>
      <feMerge>
        <feMergeNode />
        <feMergeNode in="SourceGraphic" />
      </feMerge>
    </filter>
    <filter id="auroraGlow" x="-40%" y="-40%" width="180%" height="180%">
      <feGaussianBlur stdDeviation="24" />
    </filter>
"""


def _svg_v1_floe_book() -> str:
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="1024" height="1024" viewBox="0 0 1024 1024">
  <defs>
    {COMMON_DEFS}
    <linearGradient id="bg1" x1="120" y1="92" x2="900" y2="932" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#071324" />
      <stop offset="52%" stop-color="#0D253F" />
      <stop offset="100%" stop-color="#081C2E" />
    </linearGradient>
    <radialGradient id="aurora1" cx="50%" cy="32%" r="48%">
      <stop offset="0%" stop-color="#2DD4BF" stop-opacity="0.48" />
      <stop offset="55%" stop-color="#38BDF8" stop-opacity="0.16" />
      <stop offset="100%" stop-color="#071324" stop-opacity="0" />
    </radialGradient>
    <linearGradient id="floeTop1" x1="200" y1="560" x2="824" y2="780" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#E0F7FA" />
      <stop offset="50%" stop-color="#67E8F9" />
      <stop offset="100%" stop-color="#22D3EE" />
    </linearGradient>
    <linearGradient id="floeEdge1" x1="200" y1="680" x2="824" y2="850" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#0E7490" />
      <stop offset="50%" stop-color="#14B8A6" />
      <stop offset="100%" stop-color="#0369A1" />
    </linearGradient>
    <linearGradient id="pageLeft1" x1="230" y1="260" x2="512" y2="620" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#FFFFFF" stop-opacity="0.98" />
      <stop offset="100%" stop-color="#CFFAFE" stop-opacity="0.90" />
    </linearGradient>
    <linearGradient id="pageRight1" x1="512" y1="260" x2="794" y2="620" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#A5F3FC" stop-opacity="0.94" />
      <stop offset="100%" stop-color="#38BDF8" stop-opacity="0.86" />
    </linearGradient>
    <linearGradient id="rim1" x1="92" y1="92" x2="932" y2="932" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#A5F3FC" stop-opacity="0.45" />
      <stop offset="45%" stop-color="#38BDF8" stop-opacity="0.12" />
      <stop offset="100%" stop-color="#2DD4BF" stop-opacity="0.35" />
    </linearGradient>
  </defs>
  <g clip-path="url(#squircle)">
    <rect x="92" y="92" width="840" height="840" fill="url(#bg1)" />
    <ellipse cx="512" cy="340" rx="340" ry="260" fill="url(#aurora1)" />
    <!-- 海面极光微澜 -->
    <ellipse cx="512" cy="740" rx="330" ry="72" fill="#2DD4BF" fill-opacity="0.16" filter="url(#auroraGlow)" />
    <path d="M160 742 Q340 715 512 738 T864 736" stroke="#67E8F9" stroke-opacity="0.32" stroke-width="6" fill="none" stroke-linecap="round" />

    <!-- 多面结晶浮冰底座 -->
    <g filter="url(#softShadow)">
      <!-- 浮冰水下厚度折面 -->
      <polygon points="184,650 326,574 698,574 840,650 756,774 512,824 268,774" fill="url(#floeEdge1)" />
      <!-- 右侧深海折射冰面 -->
      <polygon points="512,670 840,650 756,774 512,824" fill="#0C4A6E" fill-opacity="0.58" />
      <!-- 顶部晶莹浮冰上表面 -->
      <polygon points="184,650 336,564 688,564 840,650 676,696 512,724 348,696" fill="url(#floeTop1)" />
      <!-- 冰面高光棱线 -->
      <polyline points="184,650 348,696 512,724 676,696 840,650" stroke="#FFFFFF" stroke-opacity="0.72" stroke-width="5" fill="none" />
    </g>

    <!-- 上方展开的双栏书卷（左页白玉、右页冰青） -->
    <g filter="url(#softShadow)">
      <!-- 书页背衬护板 -->
      <path d="M236 300 Q374 266 512 324 Q650 266 788 300 L788 594 Q650 562 512 618 Q374 562 236 594 Z" fill="#0F172A" fill-opacity="0.35" transform="translate(0,18)" />
      <!-- 左书页 -->
      <path d="M244 282 C244 268 258 258 274 262 C368 282 446 298 504 328 L504 606 C442 574 364 562 268 574 C253 576 244 566 244 552 Z" fill="url(#pageLeft1)" />
      <!-- 右书页 -->
      <path d="M780 282 C780 268 766 258 750 262 C656 282 578 298 520 328 L520 606 C582 574 660 562 756 574 C771 576 780 566 780 552 Z" fill="url(#pageRight1)" />
      <!-- 居中书脊极光光柱 -->
      <rect x="503" y="324" width="18" height="284" rx="9" fill="#FFFFFF" fill-opacity="0.92" />
      <!-- 双栏句子对照高光条 -->
      <rect x="292" y="346" width="156" height="22" rx="11" fill="#0E7490" fill-opacity="0.28" />
      <rect x="292" y="394" width="166" height="24" rx="12" fill="#14B8A6" fill-opacity="0.95" />
      <rect x="292" y="446" width="136" height="20" rx="10" fill="#0E7490" fill-opacity="0.26" />
      <rect x="292" y="492" width="152" height="20" rx="10" fill="#0E7490" fill-opacity="0.22" />

      <rect x="572" y="346" width="154" height="22" rx="11" fill="#083344" fill-opacity="0.32" />
      <rect x="572" y="394" width="162" height="24" rx="12" fill="#FFFFFF" fill-opacity="0.92" />
      <rect x="572" y="446" width="140" height="20" rx="10" fill="#083344" fill-opacity="0.28" />
      <rect x="572" y="492" width="148" height="20" rx="10" fill="#083344" fill-opacity="0.24" />
    </g>

    <!-- 顶部北极星微光点缀 -->
    <path d="M512 180 L522 212 L554 222 L522 232 L512 264 L502 232 L470 222 L502 212 Z" fill="#A5F3FC" fill-opacity="0.92" />
  </g>
  <rect x="92" y="92" width="840" height="840" rx="190" ry="190" fill="none" stroke="url(#rim1)" stroke-width="5" />
</svg>"""


def _svg_v2_bilingual_floes() -> str:
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="1024" height="1024" viewBox="0 0 1024 1024">
  <defs>
    {COMMON_DEFS}
    <linearGradient id="bg2" x1="92" y1="92" x2="932" y2="932" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#05162B" />
      <stop offset="55%" stop-color="#0B2E4E" />
      <stop offset="100%" stop-color="#071E36" />
    </linearGradient>
    <linearGradient id="floeL2" x1="170" y1="260" x2="480" y2="750" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#F0FDFA" />
      <stop offset="65%" stop-color="#CCFBF1" />
      <stop offset="100%" stop-color="#99F6E4" />
    </linearGradient>
    <linearGradient id="floeR2" x1="544" y1="260" x2="854" y2="750" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#A5F3FC" />
      <stop offset="65%" stop-color="#38BDF8" />
      <stop offset="100%" stop-color="#0284C7" />
    </linearGradient>
    <linearGradient id="bridge2" x1="360" y1="470" x2="664" y2="470" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#2DD4BF" />
      <stop offset="50%" stop-color="#FEF08A" />
      <stop offset="100%" stop-color="#38BDF8" />
    </linearGradient>
  </defs>
  <g clip-path="url(#squircle)">
    <rect x="92" y="92" width="840" height="840" fill="url(#bg2)" />
    <circle cx="512" cy="490" r="290" fill="#2DD4BF" fill-opacity="0.18" filter="url(#auroraGlow)" />
    <!-- 海底碎冰装饰 -->
    <polygon points="150,760 220,730 270,790 180,825" fill="#38BDF8" fill-opacity="0.22" />
    <polygon points="780,220 845,250 820,310 745,280" fill="#2DD4BF" fill-opacity="0.22" />

    <!-- 左栏浮冰块（原文） -->
    <g filter="url(#softShadow)">
      <polygon points="184,274 446,232 480,320 474,724 388,782 178,708 164,460" fill="#0F766E" fill-opacity="0.55" transform="translate(-8,24)" />
      <polygon points="184,274 446,232 480,320 474,724 388,760 178,686 164,460" fill="url(#floeL2)" />
      <rect x="218" y="346" width="194" height="26" rx="13" fill="#0F172A" fill-opacity="0.18" />
      <rect x="218" y="400" width="210" height="26" rx="13" fill="#0F172A" fill-opacity="0.16" />
      <rect x="214" y="460" width="222" height="44" rx="16" fill="#14B8A6" />
      <rect x="218" y="534" width="190" height="26" rx="13" fill="#0F172A" fill-opacity="0.16" />
      <rect x="218" y="588" width="154" height="26" rx="13" fill="#0F172A" fill-opacity="0.14" />
    </g>

    <!-- 右栏浮冰块（译文） -->
    <g filter="url(#softShadow)">
      <polygon points="550,308 846,260 864,510 832,742 586,784 544,696" fill="#075985" fill-opacity="0.65" transform="translate(8,24)" />
      <polygon points="550,308 846,260 864,510 832,720 586,760 544,676" fill="url(#floeR2)" />
      <rect x="588" y="358" width="198" height="26" rx="13" fill="#FFFFFF" fill-opacity="0.34" />
      <rect x="588" y="410" width="210" height="26" rx="13" fill="#FFFFFF" fill-opacity="0.32" />
      <rect x="580" y="460" width="224" height="44" rx="16" fill="#FFFFFF" fill-opacity="0.96" />
      <rect x="588" y="534" width="192" height="26" rx="13" fill="#FFFFFF" fill-opacity="0.30" />
      <rect x="588" y="588" width="160" height="26" rx="13" fill="#FFFFFF" fill-opacity="0.26" />
    </g>

    <!-- 同步双栏连接光桥 -->
    <rect x="424" y="472" width="176" height="20" rx="10" fill="url(#bridge2)" filter="url(#softShadow)" />
    <circle cx="512" cy="482" r="22" fill="#FFFFFF" fill-opacity="0.95" />
    <circle cx="512" cy="482" r="10" fill="#14B8A6" />
  </g>
  <rect x="92" y="92" width="840" height="840" rx="190" ry="190" fill="none" stroke="#7DD3FC" stroke-opacity="0.34" stroke-width="5" />
</svg>"""


def _svg_v3_prism_bookmark() -> str:
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="1024" height="1024" viewBox="0 0 1024 1024">
  <defs>
    {COMMON_DEFS}
    <linearGradient id="bg3" x1="150" y1="92" x2="880" y2="932" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#0B1020" />
      <stop offset="50%" stop-color="#14233F" />
      <stop offset="100%" stop-color="#0C3547" />
    </linearGradient>
    <linearGradient id="iceBack3" x1="280" y1="200" x2="760" y2="780" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#38BDF8" stop-opacity="0.95" />
      <stop offset="100%" stop-color="#0369A1" stop-opacity="0.92" />
    </linearGradient>
    <linearGradient id="iceFront3" x1="260" y1="260" x2="720" y2="780" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#FFFFFF" stop-opacity="0.96" />
      <stop offset="48%" stop-color="#E0F2FE" stop-opacity="0.88" />
      <stop offset="100%" stop-color="#7DD3FC" stop-opacity="0.84" />
    </linearGradient>
    <linearGradient id="bookmark3" x1="560" y1="210" x2="660" y2="620" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#5EEAD4" />
      <stop offset="100%" stop-color="#0D9488" />
    </linearGradient>
  </defs>
  <g clip-path="url(#squircle)">
    <rect x="92" y="92" width="840" height="840" fill="url(#bg3)" />
    <ellipse cx="640" cy="270" rx="280" ry="220" fill="#2DD4BF" fill-opacity="0.28" filter="url(#auroraGlow)" />
    <!-- 底座水位与冰影 -->
    <polygon points="150,760 512,686 874,760 874,932 150,932" fill="#082F49" fill-opacity="0.65" />

    <!-- 错层冰晶书册 -->
    <g filter="url(#softShadow)">
      <!-- 后层深冰封底 -->
      <path d="M336 218 L704 218 C734 218 756 240 756 270 L756 710 L512 790 L336 734 Z" fill="url(#iceBack3)" />
      <!-- 中层玻璃书页折面 -->
      <path d="M298 250 L664 250 C694 250 716 272 716 302 L716 742 L298 742 Z" fill="#BAE6FD" fill-opacity="0.55" />
      <!-- 主书册：左面冰晶切面（融合冰峰剪影） -->
      <path d="M256 300 C256 274 278 252 304 252 L636 252 C666 252 688 274 688 304 L688 730 C688 760 666 782 636 782 L304 782 C278 782 256 760 256 734 Z" fill="url(#iceFront3)" />
      <!-- 书脊垂直晶棱 -->
      <rect x="256" y="252" width="68" height="530" rx="22" fill="#0284C7" fill-opacity="0.88" />
      <!-- 书封面浮冰折纸山峰图案 -->
      <polygon points="370,636 474,458 552,554 606,496 650,636" fill="#0EA5E9" fill-opacity="0.28" />
      <polygon points="370,636 474,458 518,636" fill="#0284C7" fill-opacity="0.34" />
      <!-- 学术文本横条 -->
      <rect x="372" y="348" width="246" height="22" rx="11" fill="#0F172A" fill-opacity="0.22" />
      <rect x="372" y="394" width="186" height="20" rx="10" fill="#0F172A" fill-opacity="0.16" />
      <!-- 发光极光书签 -->
      <polygon points="564,218 646,218 646,456 605,416 564,456" fill="url(#bookmark3)" />
      <!-- 书签顶部北极星 -->
      <path d="M605 268 L613 292 L637 300 L613 308 L605 332 L597 308 L573 300 L597 292 Z" fill="#FFFFFF" />
    </g>
  </g>
  <rect x="92" y="92" width="840" height="840" rx="190" ry="190" fill="none" stroke="#A5F3FC" stroke-opacity="0.35" stroke-width="5" />
</svg>"""


def _svg_v4_arctic_daylight() -> str:
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="1024" height="1024" viewBox="0 0 1024 1024">
  <defs>
    {COMMON_DEFS}
    <linearGradient id="bg4" x1="92" y1="92" x2="932" y2="932" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#F8FAFC" />
      <stop offset="55%" stop-color="#E0F2FE" />
      <stop offset="100%" stop-color="#CCFBF1" />
    </linearGradient>
    <linearGradient id="floe4" x1="190" y1="530" x2="834" y2="790" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#0284C7" />
      <stop offset="52%" stop-color="#0D9488" />
      <stop offset="100%" stop-color="#0F766E" />
    </linearGradient>
    <linearGradient id="book4" x1="250" y1="240" x2="770" y2="610" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#0F172A" />
      <stop offset="100%" stop-color="#1E3A5F" />
    </linearGradient>
  </defs>
  <g clip-path="url(#squircle)">
    <rect x="92" y="92" width="840" height="840" fill="url(#bg4)" />
    <!-- 浅水波纹理 -->
    <ellipse cx="512" cy="706" rx="340" ry="74" fill="#0EA5E9" fill-opacity="0.14" />

    <!-- 下方深海浮冰底座 -->
    <g filter="url(#softShadow)">
      <polygon points="186,640 342,562 682,562 838,640 738,766 512,812 286,766" fill="#0C4A6E" />
      <polygon points="186,640 342,554 682,554 838,640 670,694 512,724 354,694" fill="url(#floe4)" />
      <polyline points="186,640 354,694 512,724 670,694 838,640" stroke="#99F6E4" stroke-opacity="0.85" stroke-width="5" fill="none" />
    </g>

    <!-- 上方沉稳深海蓝展开书卷 -->
    <g filter="url(#softShadow)">
      <path d="M244 274 C244 258 260 248 278 252 C372 272 448 292 504 326 L504 606 C442 572 364 558 268 572 C252 574 244 562 244 548 Z" fill="url(#book4)" />
      <path d="M780 274 C780 258 764 248 746 252 C652 272 576 292 520 326 L520 606 C582 572 660 558 756 572 C772 574 780 562 780 548 Z" fill="#0284C7" />
      <rect x="503" y="322" width="18" height="286" rx="9" fill="#5EEAD4" />
      <rect x="292" y="346" width="154" height="22" rx="11" fill="#E0F2FE" fill-opacity="0.34" />
      <rect x="292" y="396" width="164" height="24" rx="12" fill="#2DD4BF" />
      <rect x="292" y="450" width="136" height="20" rx="10" fill="#E0F2FE" fill-opacity="0.28" />
      <rect x="572" y="346" width="154" height="22" rx="11" fill="#FFFFFF" fill-opacity="0.36" />
      <rect x="572" y="396" width="162" height="24" rx="12" fill="#FFFFFF" fill-opacity="0.95" />
      <rect x="572" y="450" width="138" height="20" rx="10" fill="#FFFFFF" fill-opacity="0.30" />
    </g>
  </g>
  <rect x="92" y="92" width="840" height="840" rx="190" ry="190" fill="none" stroke="#FFFFFF" stroke-opacity="0.9" stroke-width="6" />
</svg>"""


def _svg_v5_polar_compass() -> str:
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="1024" height="1024" viewBox="0 0 1024 1024">
  <defs>
    {COMMON_DEFS}
    <linearGradient id="bg5" x1="120" y1="92" x2="900" y2="932" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#07111F" />
      <stop offset="55%" stop-color="#10243C" />
      <stop offset="100%" stop-color="#0B2E3C" />
    </linearGradient>
    <linearGradient id="star5" x1="412" y1="180" x2="612" y2="480" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#FFFFFF" />
      <stop offset="50%" stop-color="#67E8F9" />
      <stop offset="100%" stop-color="#2DD4BF" />
    </linearGradient>
  </defs>
  <g clip-path="url(#squircle)">
    <rect x="92" y="92" width="840" height="840" fill="url(#bg5)" />
    <circle cx="512" cy="340" r="240" fill="#38BDF8" fill-opacity="0.22" filter="url(#auroraGlow)" />
    <!-- 外围罗盘刻度光环 -->
    <circle cx="512" cy="380" r="210" fill="none" stroke="#67E8F9" stroke-opacity="0.22" stroke-width="3" stroke-dasharray="10 14" />

    <!-- 下方多块错落浮冰 -->
    <g filter="url(#softShadow)">
      <polygon points="150,694 278,634 404,678 340,786 196,766" fill="#0E7490" fill-opacity="0.72" />
      <polygon points="620,678 750,630 874,698 810,776 668,790" fill="#0E7490" fill-opacity="0.72" />
      <polygon points="270,698 410,618 614,618 754,698 634,804 512,834 390,804" fill="#67E8F9" />
      <polygon points="270,698 512,744 754,698 634,804 512,834 390,804" fill="#14B8A6" fill-opacity="0.82" />
    </g>

    <!-- 中层展开玉白书页 -->
    <g filter="url(#softShadow)">
      <path d="M266 476 C356 446 442 462 504 500 L504 676 C440 640 356 628 266 648 Z" fill="#F8FAFC" />
      <path d="M758 476 C668 446 582 462 520 500 L520 676 C584 640 668 628 758 648 Z" fill="#BAE6FD" />
      <rect x="504" y="496" width="16" height="182" rx="8" fill="#2DD4BF" />
    </g>

    <!-- 书心上方悬浮四芒冰晶罗盘星针 -->
    <g filter="url(#softShadow)">
      <polygon points="512,186 552,316 682,356 552,396 512,526 472,396 342,356 472,316" fill="url(#star5)" />
      <polygon points="512,186 552,316 512,356" fill="#FFFFFF" />
      <polygon points="512,526 472,396 512,356" fill="#0D9488" fill-opacity="0.72" />
      <circle cx="512" cy="356" r="24" fill="#0F172A" stroke="#A5F3FC" stroke-width="5" />
    </g>
  </g>
  <rect x="92" y="92" width="840" height="840" rx="190" ry="190" fill="none" stroke="#67E8F9" stroke-opacity="0.32" stroke-width="5" />
</svg>"""


def _svg_v6_minimal_origami() -> str:
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="1024" height="1024" viewBox="0 0 1024 1024">
  <defs>
    {COMMON_DEFS}
    <linearGradient id="bg6" x1="92" y1="92" x2="932" y2="932" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#090D16" />
      <stop offset="100%" stop-color="#111C2D" />
    </linearGradient>
    <linearGradient id="topL6" x1="250" y1="220" x2="512" y2="540" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#F8FAFC" />
      <stop offset="100%" stop-color="#BAE6FD" />
    </linearGradient>
    <linearGradient id="topR6" x1="512" y1="220" x2="774" y2="540" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#5EEAD4" />
      <stop offset="100%" stop-color="#0EA5E9" />
    </linearGradient>
    <linearGradient id="botL6" x1="220" y1="540" x2="512" y2="790" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#38BDF8" stop-opacity="0.92" />
      <stop offset="100%" stop-color="#0369A1" stop-opacity="0.95" />
    </linearGradient>
    <linearGradient id="botR6" x1="512" y1="540" x2="804" y2="790" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#2DD4BF" stop-opacity="0.92" />
      <stop offset="100%" stop-color="#0F766E" stop-opacity="0.95" />
    </linearGradient>
  </defs>
  <g clip-path="url(#squircle)">
    <rect x="92" y="92" width="840" height="840" fill="url(#bg6)" />
    <ellipse cx="512" cy="512" rx="300" ry="260" fill="#2DD4BF" fill-opacity="0.14" filter="url(#auroraGlow)" />

    <!-- 对称折纸几何：上方浮冰双翼/书页峰顶，下方水下冰山/倒影书脊 -->
    <g filter="url(#softShadow)">
      <!-- 上半部：既是山峰又是打开的书页 -->
      <polygon points="512,216 250,478 512,530" fill="url(#topL6)" />
      <polygon points="512,216 774,478 512,530" fill="url(#topR6)" />
      <!-- 中轴水线发光分界 -->
      <rect x="208" y="518" width="608" height="12" rx="6" fill="#FFFFFF" fill-opacity="0.88" />
      <!-- 下半部：冰山海面以下菱面与双栏镜像 -->
      <polygon points="228,546 512,546 512,796 320,694" fill="url(#botL6)" />
      <polygon points="796,546 512,546 512,796 704,694" fill="url(#botR6)" />
      <!-- 书页折角高光三角 -->
      <polygon points="512,356 410,458 512,486" fill="#0F172A" fill-opacity="0.12" />
      <polygon points="512,356 614,458 512,486" fill="#FFFFFF" fill-opacity="0.22" />
    </g>
  </g>
  <rect x="92" y="92" width="840" height="840" rx="190" ry="190" fill="none" stroke="#94A3B8" stroke-opacity="0.22" stroke-width="4" />
</svg>"""


SVG_BUILDERS = {
    "v1_floe_book": _svg_v1_floe_book,
    "v2_bilingual_floes": _svg_v2_bilingual_floes,
    "v3_prism_bookmark": _svg_v3_prism_bookmark,
    "v4_arctic_daylight": _svg_v4_arctic_daylight,
    "v5_polar_compass": _svg_v5_polar_compass,
    "v6_minimal_origami": _svg_v6_minimal_origami,
}


def render_svg_to_png(svg_code: str, out_png: Path, size: int = 1024) -> None:
    out_png.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", suffix=".svg", delete=False, encoding="utf-8") as tmp:
        tmp.write(svg_code)
        svg_path = Path(tmp.name)
    try:
        rsvg = shutil.which("rsvg-convert") or "/opt/homebrew/bin/rsvg-convert"
        if Path(rsvg).exists():
            subprocess.run([rsvg, "-w", str(size), "-h", str(size), str(svg_path), "-o", str(out_png)], check=True)
            return
        # 兜底使用 PyMuPDF 渲染
        import fitz
        doc = fitz.open(str(svg_path))
        page = doc[0]
        zoom = size / max(1.0, float(page.rect.width))
        pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=True)
        pix.save(str(out_png))
        doc.close()
    finally:
        svg_path.unlink(missing_ok=True)


def export_all_candidates(out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    rendered: list[tuple[str, str, Image.Image]] = []
    for key, meta in VARIANTS.items():
        svg_code = SVG_BUILDERS[key]()
        svg_file = out_dir / f"{key}.svg"
        png_file = out_dir / f"{key}.png"
        svg_file.write_text(svg_code, encoding="utf-8")
        render_svg_to_png(svg_code, png_file, size=1024)
        rendered.append((key, meta["title"], Image.open(png_file).convert("RGBA")))

    # 生成 3x2 高清对比总览图
    cols, rows = 3, 2
    tile_w, tile_h = 420, 440
    margin = 36
    grid_w = margin * 2 + cols * tile_w + (cols - 1) * 28
    grid_h = margin * 2 + rows * tile_h + (rows - 1) * 28 + 64
    overview = Image.new("RGBA", (grid_w, grid_h), (12, 17, 29, 255))
    draw = ImageDraw.Draw(overview)

    font_title = ImageFont.load_default()
    font_sub = ImageFont.load_default()
    for fp in ("/System/Library/Fonts/PingFang.ttc", "/System/Library/Fonts/STHeiti Medium.ttc"):
        if Path(fp).exists():
            try:
                font_title = ImageFont.truetype(fp, 28)
                font_sub = ImageFont.truetype(fp, 19)
                break
            except Exception:
                pass

    draw.text((margin, 24), "FloeScholar 应用图标候选方案（点击查看详情 / 可随时切换任意编号）", fill=(241, 245, 249, 255), font=font_title)

    for idx, (key, title, im) in enumerate(rendered):
        r, c = divmod(idx, cols)
        x0 = margin + c * (tile_w + 28)
        y0 = margin + 56 + r * (tile_h + 28)
        draw.rounded_rectangle([x0, y0, x0 + tile_w, y0 + tile_h], radius=24, fill=(22, 31, 48, 255), outline=(56, 189, 248, 55), width=2)
        thumb = im.resize((320, 320), Image.Resampling.LANCZOS)
        overview.paste(thumb, (x0 + (tile_w - 320) // 2, y0 + 22), thumb)
        draw.text((x0 + 24, y0 + 362), title, fill=(226, 232, 240, 255), font=font_sub)

    overview_path = out_dir / "overview_grid.png"
    overview.save(overview_path, format="PNG")
    return overview_path


def build_icns(out_icns: Path, variant: str = "v1_floe_book") -> None:
    if variant not in SVG_BUILDERS:
        variant = "v1_floe_book"
    iconset_dir = out_icns.parent / "FloeScholar.iconset"
    if iconset_dir.exists():
        shutil.rmtree(iconset_dir)
    iconset_dir.mkdir(parents=True, exist_ok=True)

    master_png = out_icns.parent / "_master_1024.png"
    render_svg_to_png(SVG_BUILDERS[variant](), master_png, size=1024)
    master = Image.open(master_png).convert("RGBA")

    specs = [
        ("icon_16x16.png", 16),
        ("icon_16x16@2x.png", 32),
        ("icon_32x32.png", 32),
        ("icon_32x32@2x.png", 64),
        ("icon_128x128.png", 128),
        ("icon_128x128@2x.png", 256),
        ("icon_256x256.png", 256),
        ("icon_256x256@2x.png", 512),
        ("icon_512x512.png", 512),
        ("icon_512x512@2x.png", 1024),
    ]
    for filename, px in specs:
        resized = master.resize((px, px), Image.Resampling.LANCZOS)
        resized.save(iconset_dir / filename, format="PNG")

    subprocess.run(["/usr/bin/iconutil", "-c", "icns", str(iconset_dir), "-o", str(out_icns)], check=True)
    shutil.rmtree(iconset_dir, ignore_errors=True)
    master_png.unlink(missing_ok=True)
    print(f"Generated {out_icns} (variant={variant})")


def main() -> None:
    parser = argparse.ArgumentParser(description="生成 FloeScholar 浮冰阅读器高清 macOS 图标")
    parser.add_argument("out_icns", nargs="?", default="FloeScholar.icns", help="输出 .icns 路径")
    parser.add_argument("--variant", default="v1_floe_book", choices=list(SVG_BUILDERS.keys()), help="选定图标风格")
    parser.add_argument("--export-all", dest="export_all", default="", help="导出全部 6 款对比图与总览图到指定目录")
    args = parser.parse_args()

    if args.export_all:
        ov = export_all_candidates(Path(args.export_all))
        print(f"Exported 6 variants + overview to {ov}")
        return

    build_icns(Path(args.out_icns), variant=args.variant)


if __name__ == "__main__":
    main()
