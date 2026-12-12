import json

y = 1.0
dt = 0.1
for _ in range(10):
    y -= dt * y
print(f"y_final={y:.6f}")
json.dump({"y_final": y, "dt": dt, "steps": 10}, open("metrics.json", "w"))
