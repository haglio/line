from __future__ import annotations

from shared_ui.icons_svg import svg_icon
from shared_ui.palette import LOADING_ACCENT, LOADING_TROUGH, as_hex
from shared_ui.spacing import BUTTON_RADIUS, GAP_DIALOG, GAP_MEDIUM, GAP_SMALL
from shared_ui.type_scale import SIZE_BODY, in_pixels

NUMBERS_HEADING = "Scorecard"
TIMELINE_HEADING = "Timeline"
CHEVRON_H = 14
LOADING_BAR_H = 6
LOADING_BAR = "<div class=loading-bar><div class=loading-bar-fill></div></div>"


def collapsible(key: str, heading: str, body: str, *, beside_the_heading: str = "") -> str:
    return (f"<details class=section data-section={key} open><summary>"
            f"<span class=chevron>{svg_icon('chevron_right', size=CHEVRON_H)}</span><h2>{heading}</h2>"
            f"{beside_the_heading}</summary>{body}</details>")


SECTION_STYLE = f"""
.section {{ margin:0 0 {GAP_DIALOG}px }}
.section > summary {{ display:flex; flex-wrap:wrap; align-items:baseline; gap:{GAP_SMALL}px {GAP_DIALOG}px;
  list-style:none; cursor:pointer; margin:0 0 {GAP_MEDIUM}px }}
.section > summary::-webkit-details-marker {{ display:none }}
.section > summary h2 {{ font-size:{in_pixels(SIZE_BODY)}px; font-weight:bold; margin:0 }}
.section > summary .legend {{ margin-left:auto }}
.section:not([open]) > summary .legend {{ display:none }}
.chevron {{ align-self:center; display:inline-flex; color:var(--ink2); transition:transform .15s }}
.chevron * {{ fill:currentColor }}
.section[open] > summary .chevron {{ transform:rotate(90deg) }}
.loading-bar {{ position:relative; overflow:hidden; height:{LOADING_BAR_H}px; border-radius:{BUTTON_RADIUS}px;
  background:{as_hex(LOADING_TROUGH)}; margin:{GAP_SMALL}px 0 0; max-width:360px }}
.loading-bar-fill {{ position:absolute; top:0; bottom:0; width:30%; border-radius:{BUTTON_RADIUS}px;
  background:{as_hex(LOADING_ACCENT)}; animation:loading-bar-moves 1.4s ease-in-out infinite }}
@keyframes loading-bar-moves {{ from {{ left:-30% }} to {{ left:100% }} }}
"""

SECTION_SCRIPT = """
const closedSections = () => {
  try { return new Set(JSON.parse(localStorage.getItem('line-closed-sections') || '[]')); } catch (error) { return new Set(); }
};
const closedAtStart = closedSections();
document.querySelectorAll('details.section').forEach(section => {
  if (closedAtStart.has(section.dataset.section)) section.open = false;
  section.addEventListener('toggle', () => {
    const closed = closedSections();
    if (section.open) closed.delete(section.dataset.section); else closed.add(section.dataset.section);
    try { localStorage.setItem('line-closed-sections', JSON.stringify([...closed])); } catch (error) {}
  });
});
"""
