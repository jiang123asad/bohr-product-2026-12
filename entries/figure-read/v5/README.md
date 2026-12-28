# 面板坐标标定器

Python 3.10+ 标准库，离线执行。运行 python -B calibrate.py example.json 和 python -B test.py。示例完全合成，横轴读数 5 s，纵轴 10 a.u.，上端大于 10，下端小于 10。脚本不做 OCR 和曲线分割。

每个面板输入 panel、locator、axes 和 points。同一图像左上为原点，x 向右，y 向下。每条轴给 scale（linear 或 log10）、unit、ticks 的像素与读数对，以及根据图像质量设定的 tolerance_px。双轴给独立 ID。每点填 id、series、xaxis、yaxis、center、radius_px，可选 caps_y 是误差端点像素纵坐标。刻度、端点和定位必须在同一裁切坐标系。另存原始图、裁切参数、图例映射、误差定义和读数依据。

用最小二乘拟合数值或其常用对数与像素的一次关系，输出斜率、截距和像素反算残差。sensitivity 只改变点的定位，未包含轴拟合误差。超出刻度覆盖标 outside，两个刻度无法检验轴型，必须另行查证。不支持非正对数、分类轴、透视或跨断点插值。误差过大时查刻度与轴型，不任意放松容差。
