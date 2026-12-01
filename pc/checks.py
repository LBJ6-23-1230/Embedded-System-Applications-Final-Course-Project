"""Exercise the real firmware through QEMU UART. Report only observed outcomes."""

from collections import deque
import csv
import json
from statistics import median
from time import monotonic, sleep

from .model import classify, train
from .scenarios import SCENARIOS, alarm_level, threshold_mask
from .transport import Guest, Health, Sample


CSV_FIELDS = ("sequence", "tick", "temp10", "humidity10", "lux", "filtered_temp10",
              "filtered_humidity10", "filtered_lux", "knn", "requested", "confirmed", "level")


def sample_row(sample):
    return (sample.sequence, sample.tick, *sample.raw, *sample.filtered, sample.label,
            sample.requested, sample.active, sample.level)


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def verify(qemu, firmware, evidence):
    _, training, metrics = train()
    history = deque(maxlen=3)
    records, checks = [], []
    candidate = consecutive = active = 0
    seq = 0
    k = metrics["chosen_k"]

    with Guest(qemu, firmware, evidence / "uart-verification.log") as guest:
        ready = guest.wait_for("READY,")
        require("FreeRTOS-V11.3.3" in ready, f"Unexpected banner: {ready}")
        print(ready, flush=True)

        def transmit(reading):
            nonlocal seq, candidate, consecutive, active
            seq += 1
            guest.send(f"S,{seq},{reading[0]},{reading[1]},{reading[2]}")
            sample = Sample.decode(guest.wait_for(f"R,{seq},"))
            history.append(reading)
            expected = tuple(map(median, zip(*history))) if len(history) == 3 else reading
            mask = threshold_mask(expected)
            if candidate != mask:
                candidate, consecutive = mask, 1
            else:
                consecutive = min(3, consecutive + 1)
            if consecutive == 3:
                active = candidate

            require(sample.raw == reading and sample.filtered == expected, f"Sample {seq}: median or raw echo mismatch")
            require(sample.label == classify(expected, training, k), f"Sample {seq}: Python and firmware KNN disagree")
            require((sample.requested, sample.active, sample.level) == (mask, active, alarm_level(active)),
                    f"Sample {seq}: unexpected alarm decision {sample}")
            require(not records or sample.tick >= records[-1].tick, f"Sample {seq}: guest tick moved backwards")
            records.append(sample)
            return sample

        def record(code, name, sample=None, detail=None):
            result = {"id": code, "scenario": name, "passed": True, "detail": detail or ""}
            if sample is not None:
                result.update(sequence=sample.sequence, tick=sample.tick, label=sample.label,
                              mask=sample.active, level=sample.level)
            checks.append(result)
            print(f"PASS {code} {name}  {result['detail']}", flush=True)

        images = {"T01": "matrix-normal.png", "T02": "matrix-warning.png", "T05": "matrix-critical.png"}
        for scenario in SCENARIOS:
            for _ in range(5):
                sample = transmit(scenario.reading)
            require(sample.active == scenario.flags, f"{scenario.code} did not converge to expected alarm mask.")
            record(scenario.code, scenario.name, sample, f"mask={sample.active} level={sample.level} knn={sample.label}")
            if scenario.code in images:
                sleep(0.15)
                guest.capture_matrix(evidence / images[scenario.code])

        invalid = ("S,900,250,1100,500", "X,abc", "S," + "1" * 72)
        for line in invalid:
            guest.send(line)
            require(guest.wait_for("E,") == "E,INVALID_FRAME", "Malformed input was not rejected.")
        for _ in range(5):
            sample = transmit(SCENARIOS[0].reading)
        require(sample.active == 0, "Valid frames did not recover after invalid input.")
        record("T08", "非法及超长帧", sample, f"rejected={len(invalid)} and recovered")

        spike = transmit((790, 550, 500))
        require(spike.filtered[0] == 250 and spike.active == 0, "A single temperature spike escaped the median filter.")
        sample = transmit(SCENARIOS[0].reading)
        record("T09", "单次温度尖峰", spike, f"raw={spike.raw[0]} filtered={spike.filtered[0]} mask=0")

        deadline = monotonic() + 30
        while True:
            heartbeat = Health.decode(guest.wait_for("M,", timeout=max(0, deadline - monotonic())))
            if heartbeat.stale and heartbeat.tick - sample.tick >= 3000:
                break
            require(monotonic() < deadline, "MonitorTask did not detect a stalled stream.")
        require(heartbeat.received == len(records) and heartbeat.completed == len(records), "Queue counts did not reconcile.")
        require(heartbeat.rejected == len(invalid) and heartbeat.stack_words > 32, "Unexpected diagnostics or stack margin.")
        sleep(0.08)
        guest.capture_matrix(evidence / "matrix-stale.png")
        record("T10", "链路断流", sample, f"stale=1  tick={heartbeat.tick}  stack_min={heartbeat.stack_words} words")
        resumed = transmit(SCENARIOS[0].reading)
        deadline = monotonic() + 20
        while True:
            health = Health.decode(guest.wait_for("M,", timeout=max(0, deadline - monotonic())))
            if not health.stale and health.received == health.completed == len(records):
                break
            require(monotonic() < deadline, "Link did not recover after resuming input.")
        record("T11", "链路恢复", resumed, f"stale=0  processed={health.completed}")

    report = {"banner": ready, "cases": checks, "confirmed_frames": len(records),
              "rejected_frames": len(invalid), "minimum_free_stack_words": heartbeat.stack_words}
    with (evidence / "sample-results.csv").open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(CSV_FIELDS)
        writer.writerows(sample_row(sample) for sample in records)
    (evidence / "test-results.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"PASS {len(checks)}/{len(checks)}  {len(records)} sample frames compared with the Python reference.", flush=True)
