# Hardware and timing

Use **Einrichtung → Hardware** in the dashboard. Choose **Profil erfassen** before planning a series. Check the detected CPU, memory, GPU, OS and tool versions. Capture the profile again after changing the machine or updating tools. A missing reading is displayed as **unbekannt**. Apple unified memory is shared. Do not count it twice.

The following commands use an independent workspace and save an example tariff in EUR per kWh.

```sh
python3 -m paarlauf hardware profile --workspace runs/trial
python3 -m paarlauf hardware monitor --seconds 3 --eur-kwh 0.34 --workspace runs/trial
```

**Jetzt messen** takes a host-wide sample over 1–10 seconds. CPU load spans the interval. Memory and NVIDIA readings are snapshots. Background work can affect every measurement. Samples stay in the response. They are never added to model spending or used to rank variants.

| Source | Available observations |
| --- | --- |
| macOS | CPU via iostat, memory estimate via vm_stat, display information from system_profiler. GPU utilization and energy are unknown. |
| Linux | CPU and RAM via /proc, first NVIDIA GPU and VRAM via nvidia-smi if present. Readable RAPL package counters provide CPU package energy, with at most one counter wrap per interval. |
| Other hosts | Portable profile fields where available. Unsupported sensors remain unknown. |

Electricity cost is measured CPU package joules divided by 3,600,000 times the stored tariff. This excludes the rest of the machine. Clear the tariff field and save to remove the price.

## Interpreting a run

Open **Durchläufe**. Local LM Studio and Ollama work calls stream their responses. The first-text time ends at the first nonempty content chunk and excludes private reasoning from the displayed text. Overall throughput divides reported completion tokens by the full client request duration, including startup and prompt processing. Ollama can also report model load time and decode throughput. Servers must support streaming with usage. The client accepts up to 32 MiB of stream data including event framing, with a 2 MiB limit per line and another 2 MiB limit for all answer text combined. Invalid streams fail the call without redispatch.

The provider CLI does not establish remote hardware or server timings. Program judging is a separate measurement including container startup. Native recordings may also provide render duration, CPU time and peak resident memory. None of these readings measures inference hardware in the cloud.

## Local state

The private workspace stores the latest inventory in `hardware/profile.json` and the optional tariff in `hardware/settings.json`. New dashboard plans bind the cached profile fingerprint. This is a snapshot, without continuous hardware detection. Changing the fingerprint changes the series signature. Finish or cancel pending work before switching machines or restoring settings. Back up these files and remove or restore them with the server stopped to roll back. Existing plans and reports need no migration.
