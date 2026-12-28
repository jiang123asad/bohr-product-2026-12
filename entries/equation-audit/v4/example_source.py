from pathlib import Path
import sys
EXAMPLE='<article xmlns:m="http://www.w3.org/1998/Math/MathML">\n<p id="s1">Synthetic example. A path of L = 15 m took t = 4 s; t is positive. Mean speed was reported as 3.8 m/s, to the nearest tenth.</p>\n<disp-formula id="e1"><label>(1)</label><m:math><m:mrow><m:msub><m:mi>v</m:mi><m:mi>avg</m:mi></m:msub><m:mo>=</m:mo><m:mfrac><m:mi>L</m:mi><m:mi>t</m:mi></m:mfrac></m:mrow></m:math></disp-formula>\n</article>\n'
if __name__=="__main__":
    root=Path(sys.argv[1]);root.mkdir(parents=True,exist_ok=True)
    (root/"example.xml").write_text(EXAMPLE,encoding="utf8")
