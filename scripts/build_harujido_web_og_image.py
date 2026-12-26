"""Build a public OG banner from static text, the checked-in fonts and drawings, offline.

Uses the persistent dev-venv and PLAYWRIGHT_BROWSERS_PATH; no profile or service DB.
This is a build-time tool, never run in response to a crawler request.
"""
import argparse
import base64
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re

from PIL import Image
from PIL.PngImagePlugin import PngInfo
from playwright.sync_api import sync_playwright


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    kind = parser.add_mutually_exclusive_group()
    kind.add_argument("--new-year", action="store_true", help="Build the 2027 report banner")
    kind.add_argument("--sundial", action="store_true", help="Build the sundial page banner")
    kind.add_argument("--yut", action="store_true", help="Build the yut page banner")
    kind.add_argument("--stars", action="store_true", help="Build the birth mansion page banner")
    args = parser.parse_args()
    static = Path(__file__).resolve().parents[1] / "web/harujido_web/static"
    # The sundial headline needs one syllable outside the home page's core face.
    # The common banner sets the home page's headline in the same serif.
    extra = (("pretendard-report",) if args.sundial else ("harujido-yut",) if args.yut
             else ("harujido-stars",) if args.stars else () if args.new_year else ("harujido-serif",))
    fonts = [base64.b64encode((static / f"fonts/{name}.woff2").read_bytes()).decode()
             for name in ("pretendard-core", *extra)]
    compass = base64.b64encode((static / "icons/compass-full-light.svg").read_bytes()).decode()
    chart = (static / "icons/star-chart.svg").read_text(encoding="utf-8")
    mansions = json.loads((static.parent / "star_mansions.json").read_text(encoding="utf-8"))
    stars = next(row["figure"] for row in mansions if row["hanja"] == "參") if args.stars else None
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.route("**/*", lambda route: route.abort())
        png, printed = page.evaluate("""async ([fonts, year, sundial, yut, stars, compass, chart]) => {
          const families = fonts.map((_, index) => `Banner${index}`).join(', ');
          for (const [index, font] of fonts.entries()) {
            const face = new FontFace(`Banner${index}`, `url(data:font/woff2;base64,${font})`, {weight:'45 930'});
            document.fonts.add(await face.load());
          }
          const canvas = document.createElement('canvas'); canvas.width=1200; canvas.height=630;
          const c = canvas.getContext('2d');
          c.fillStyle='#f6f4ed'; c.fillRect(0,0,1200,630);
          const printed=[];
          const text=(s,x,y,size,color,weight=500,family=families,spacing=-.03)=>{
            c.font=`${weight} ${size}px ${family}`; c.fillStyle=color;
            c.letterSpacing=`${spacing*size}px`; c.fillText(s,x,y); printed.push(s);
          };
          const mark = new Image();
          mark.src = 'data:image/svg+xml;base64,' + compass;
          await mark.decode();
          c.drawImage(mark,63,55,42,42);
          if (year) {
            text('하루지도',120,87,30,'#192f29',730);
            text('2027년, 무엇에',62,268,83,'#192f29',760);
            text('집중하면 좋을까?',62,373,83,'#174d3d',760);
            c.fillStyle='#a6422d'; c.fillRect(68,470,56,4);
            text('무료 키워드 · 신년 리포트 미리보기',68,539,34,'#53675c',560);

            // Sunrise in an arched window, with twelve marks for the months.
            const fill = (path, color) => { c.fillStyle=color; c.fill(new Path2D(path)); };
            const arch = new Path2D('M704 566V280a216 216 0 0 1 432 0V566Z');
            c.clip(arch);
            c.fillStyle='#163f33'; c.fillRect(704,64,432,502);
            const circle = (radius) => {
              c.beginPath(); c.arc(920,314,radius,0,2*Math.PI);
            };
            c.lineWidth=1.5;
            c.strokeStyle='#739584';
            for (const r of [112,145,178]) { circle(r); c.stroke(); }
            for (let i=0; i<12; i++) {
              const a=(i/11-1)*Math.PI;
              c.beginPath(); c.arc(920+178*Math.cos(a),314+178*Math.sin(a),3.5,0,2*Math.PI);
              c.fillStyle='#f0dbac'; c.fill();
            }
            circle(78); c.fillStyle='#ffb38a'; c.fill();
            fill('M704 316 Q810 294 913 358 T1136 334V566H704Z','#a3d5b8');
            fill('M704 430 C862 442 1016 298 1136 304 V566H704Z','#669784');
            fill('M704 361 C878 362 966 515 1136 452 V566H704Z','#316753');
            fill('M704 504 C897 554 994 406 1136 396 V566H704Z','#192f29');
          } else if (sundial) {
            text('하루지도',120,87,30,'#192f29',730);
            text('조선의 해시계로 보면,',62,258,60,'#192f29',760);
            text('당신은 몇 시에',62,342,60,'#174d3d',760);
            text('태어났을까?',62,420,60,'#174d3d',760);
            c.fillStyle='#a6422d'; c.fillRect(66,478,56,4);
            text('시계와 해시계로 비교하는 태어난 시',66,542,31,'#53675c',560);

            // The page's dial: noon at the top, the double hours clockwise.
            const x=900, y=315, outer=232, inner=156, step=Math.PI/6;
            c.beginPath(); c.arc(x,y,252,0,2*Math.PI); c.fillStyle='#17241d'; c.fill();
            [...'자축인묘진사오미신유술해'].forEach((branch, i) => {
              const a=Math.PI/2+i*step;
              c.beginPath();
              c.arc(x,y,outer,a-step/2+.014,a+step/2-.014);
              c.arc(x,y,inner,a+step/2-.014,a-step/2+.014,true);
              c.closePath();
              c.fillStyle=i===4 ? '#f0c77d' : i>3 && i<9 ? '#31493c' : '#22332a'; c.fill();
              c.textAlign='center';
              text(branch,x+194*Math.cos(a),y+194*Math.sin(a)+12,34,i===4 ? '#17241d' : '#faf7f1',i===4 ? 740 : 500);
              c.textAlign='left';
            });
            const a=Math.PI/2+4*step;
            c.strokeStyle='#f0c77d'; c.lineWidth=11; c.lineCap='round';
            c.beginPath(); c.moveTo(x,y); c.lineTo(x+130*Math.cos(a),y+130*Math.sin(a)); c.stroke();
            c.beginPath(); c.arc(x,y,12,0,2*Math.PI); c.fillStyle='#faf7f1'; c.fill();
          } else if (yut) {
            text('하루지도',120,87,30,'#192f29',730);
            text('윷을 세 번 던져,',62,258,66,'#192f29',760);
            text('새해 점사를',62,346,66,'#174d3d',760);
            text('받아 보세요',62,428,66,'#174d3d',760);
            c.fillStyle='#a6422d'; c.fillRect(66,484,56,4);
            text('조선 사람들이 정초에 보던 윷점',66,546,31,'#53675c',560);
            c.beginPath(); c.roundRect(650,64,486,502,20); c.fillStyle='#17241d'; c.fill();
            [[738,true,-.12],[838,false,.05],[940,true,-.04],[1044,true,.13]].forEach(([x,flat,turn]) => {
              c.save(); c.translate(x,315); c.rotate(turn);
              c.beginPath(); c.roundRect(-36,-172,72,344,31); c.fillStyle=flat ? '#f4e3bd' : '#7a4a24'; c.fill();
              c.lineCap='round'; c.strokeStyle=flat ? '#cbae74' : '#f4e3bd'; c.lineWidth=flat ? 3 : 7;
              c.beginPath();
              if (flat) { c.moveTo(0,-130); c.lineTo(0,130); }
              else for (const y of [-96,0,96]) { c.moveTo(-16,y-16); c.lineTo(16,y+16); c.moveTo(16,y-16); c.lineTo(-16,y+16); }
              c.stroke(); c.restore();
            });
          } else if (stars) {
            text('하루지도',120,87,30,'#192f29',730);
            text('옛 별자리 스물일곱,',62,258,60,'#192f29',760);
            text('당신은 어느 별에',62,342,60,'#174d3d',760);
            text('태어났을까?',62,420,60,'#174d3d',760);
            c.fillStyle='#a6422d'; c.fillRect(66,478,56,4);
            text('생일로 찾는 숙요경의 별자리',66,542,31,'#53675c',560);
            c.beginPath(); c.roundRect(650,64,486,502,20); c.fillStyle='#17241d'; c.fill();
            const at=([x,y]) => [893+2*x, 315+2*y];
            c.strokeStyle='#7f9c8b'; c.lineWidth=3; c.lineCap='round';
            for (const line of stars.lines) {
              c.beginPath(); line.forEach((star, i) => c[i ? 'lineTo' : 'moveTo'](...at(stars.stars[star]))); c.stroke();
            }
            c.fillStyle='#f0c77d';
            for (const star of stars.stars) {
              c.beginPath(); c.arc(...at(star),Math.max(4.5,13.5-1.7*star[2]),0,2*Math.PI); c.fill();
            }
          } else {
            text('하루지도',120,87,30,'#192f29',730);
            text('결정 전 시기를 살피는',62,272,66,'#192f29',500,'Banner1',-.04);
            text('조선·고려 천문 역법 지도',62,361,66,'#174d3d',500,'Banner1',-.04);
            c.fillStyle='#a6422d'; c.fillRect(66,454,56,4);
            text('계산 근거와 해석을 나눠 적어요',66,526,34,'#53675c',560);

            // The home page's star chart on a dark disc, with fainter lines and larger dots
            // so that it still reads as a sky in a small preview.
            const x=1160, y=315, r=372;
            c.beginPath(); c.arc(x,y,r+7,0,2*Math.PI); c.fillStyle='#163f33'; c.fill();
            const sky = new Image();
            sky.src = 'data:image/svg+xml,' + encodeURIComponent(chart.replace('>', ` width="1000" height="1000"><style>
              :root { stroke:#fbf7ef }
              g { stroke:#9dbba9; stroke-width:2; stroke-opacity:.45 }
              g + circle { stroke:#e79c79; stroke-width:3.4; stroke-opacity:1 }
              [pathLength] { stroke-opacity:.6 }
              [pathLength] + path { stroke:#f0c77d; stroke-width:5.5 }
              ${[4,6,8,11].map(dot => `[stroke-width="${dot}"] { stroke-width:${1.6*dot} }`).join(' ')}
            </style>`));
            await sky.decode();
            c.drawImage(sky,x-r,y-r,2*r,2*r);
            // The sun on the ecliptic at 동지, its farthest point from the pole.
            c.beginPath(); c.arc(x-.539*r,y-.539*r,23,0,2*Math.PI); c.fillStyle='#ffb38a'; c.fill();
          }
          return [canvas.toDataURL('image/png').split(',')[1], printed.join(' ')];
        }""", [fonts, args.new_year, args.sundial, args.yut, stars, compass, chart])
        browser.close()
    name = "new-year-2027" if args.new_year else "sundial" if args.sundial else "yut" if args.yut else "stars" if args.stars else "harujido-og"
    target = static / "share" / f"{name}.png"
    target.parent.mkdir(exist_ok=True)
    # The printed words stay in the file, so a test can compare the drawing with the page.
    info = PngInfo()
    info.add_itxt("Description", printed)
    Image.open(BytesIO(base64.b64decode(png))).convert("RGB").save(target, optimize=True, pnginfo=info)
    # A preview service may keep a thumbnail by its address, so a new picture gets a new one
    # on every page that carries a version.
    version = sha256(target.read_bytes()).hexdigest()[:8]
    for page in static.glob("*.html"):
        old = page.read_text(encoding="utf-8")
        new = re.sub(rf"(/assets/share/{name}\.png\?v=)\w*", rf"\g<1>{version}", old)
        if new != old:
            page.write_text(new, encoding="utf-8")
    print(f"Built {target.name}: 1200×630, {target.stat().st_size} bytes; common copy only")


if __name__ == "__main__":
    main()
