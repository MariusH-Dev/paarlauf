# Paarlauf

Compare coding workflows on the same task. Record every attempt, including
retries, and account for work and evaluation separately.

Run these examples with Python 3.11 or newer from the project directory.
The simulation compares a direct solution with a test-writing review.
Both use deterministic rules and a virtual clock.

```sh
python3 -m paarlauf simulate --case minimum --pairs 3 --wall-s 60
python3 -m paarlauf report examples/plan.v1.json examples/attempts.v1.json --report-id demo-report-1
```

The [synthetic report](docs/report.example.json) includes a timeout. Both
workflows pass. B needs two attempts and spends an extra $0.20.

[MIT license](LICENSE) · Marius Hübbertz
