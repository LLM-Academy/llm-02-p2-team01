"""발표용 확대 장면을 파워포인트 '모핑' 전환 세 장으로 만든다.

research/1215/terrain_zoom 의 그림 세 장(1215_terrain_zoom_{korea,daegu,area}.png)과 자리 맞춤값(data/align.json)을 쓴다.
그림과 맞춤값은 index.html?mode=still 이 만든다.

장마다 그 단계 그림을 꽉 채우고, 다음 단계 그림은 이 그림 속 자리에 작게 투명하게 둔다.
다음 장에서는 거꾸로 앞 그림을 크게 키워 투명하게 둔다. 그래서 모핑이 앞 그림을 키우며 지우고 다음 그림을 키우며 띄운다.
같은 그림은 이름 앞에 !! 를 붙여 장끼리 짝을 맞춘다(파워포인트 모핑 규칙).
키노트는 '매직 무브'가 같은 일을 한다(파워포인트 파일을 열면 전환은 다시 골라야 할 수 있다).

실행(저장소 맨 위에서): .venv/bin/python -X utf8 scripts/make_terrain_zoom_pptx.py
"""
import json
from pathlib import Path

from lxml import etree
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.util import Emu, Pt

ROOT = Path(__file__).resolve().parents[1]
DIR = ROOT / "research/1215/terrain_zoom"
ORDER = ["korea", "daegu", "area"]
SOURCE = ("높이는 보기 좋게 과장한 그림 효과예요. 높이: AWS Terrain Tiles · Copernicus DEM GLO-30. "
          "경계: admdongkor ver20261001(통계청 SGIS 행정동 경계 가공, CC BY 4.0).")
P = "http://schemas.openxmlformats.org/presentationml/2006/main"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
MORPH = (
    '<mc:AlternateContent xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006">'
    '<mc:Choice xmlns:p159="http://schemas.microsoft.com/office/powerpoint/2015/09/main" Requires="p159">'
    f'<p:transition xmlns:p="{P}" spd="slow" xmlns:p14="http://schemas.microsoft.com/office/powerpoint/2010/main" p14:dur="2000">'
    '<p159:morph option="byObject"/></p:transition></mc:Choice>'
    f'<mc:Fallback><p:transition xmlns:p="{P}" spd="slow"><p:fade/></p:transition></mc:Fallback></mc:AlternateContent>'
)


def main():
    al = json.loads((DIR / "data/align.json").read_text(encoding="utf-8"))
    W, H = al["W"], al["H"]
    prs = Presentation()
    prs.slide_width, prs.slide_height = Emu(12192000), Emu(12192000 * H // W)
    k = prs.slide_width / W  # 그림 1px 의 EMU

    def pic(slide, name, x, y, scale, hidden):
        s = slide.shapes.add_picture(str(DIR / f"1215_terrain_zoom_{name}.png"), Emu(round(x)), Emu(round(y)),
                                     Emu(round(prs.slide_width * scale)), Emu(round(prs.slide_height * scale)))
        s.name = f"!!{name}"
        if hidden:  # 완전히 투명(모핑이 이 상태에서 / 이 상태로 바뀐다)
            blip = s._element.find(f".//{{{A}}}blip")
            etree.SubElement(blip, f"{{{A}}}alphaModFix", amt="0")
        return s

    for i, name in enumerate(ORDER):
        slide = prs.slides.add_slide(prs.slide_layouts[6])  # 빈 장
        if i > 0:  # 앞 단계 그림을 이 단계 자리에 맞게 크게, 투명하게
            a = al["align"][name]
            pic(slide, ORDER[i - 1], -a["tx"] / a["scale"] * k, -a["ty"] / a["scale"] * k, 1 / a["scale"], True)
        pic(slide, name, 0, 0, 1, False)
        if i + 1 < len(ORDER):  # 다음 단계 그림을 이 그림 속 자리에 작게, 투명하게
            a = al["align"][ORDER[i + 1]]
            pic(slide, ORDER[i + 1], a["tx"] * k, a["ty"] * k, a["scale"], True)
        tb = slide.shapes.add_textbox(Emu(round(prs.slide_width * 0.03)), Emu(round(prs.slide_height * 0.935)),
                                      Emu(round(prs.slide_width * 0.94)), Emu(round(prs.slide_height * 0.05)))
        tb.name = "!!source"
        r = tb.text_frame.paragraphs[0].add_run()
        r.text = SOURCE
        r.font.size, r.font.color.rgb = Pt(10), RGBColor(0x6B, 0x6B, 0x6B)
        if i > 0:  # 전환: 모핑(못 쓰는 프로그램은 페이드)
            el = slide._element
            el.insert(list(el).index(el.find(f"{{{P}}}clrMapOvr")) + 1, etree.fromstring(MORPH))
    out = DIR / "1215_terrain_zoom_morph.pptx"
    prs.save(out)
    print("저장:", out)


if __name__ == "__main__":
    main()
