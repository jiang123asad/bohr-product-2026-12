import json

y = 1.0
dt = 0.2
for _ in range(5):
    y -= dt * y
print(f"y_final={y:.6f}")
json.dump({"y_final": y, "dt": dt, "steps": 5}, open("metrics.json", "w"))
