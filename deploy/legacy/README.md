# Legacy images (not used by the professor pack)

The pack in `deploy/local_pack/` is the system to run. These two images belong to the older hosted setup and are kept for reference:

- `Dockerfile`: the dashboard server for a hosted Supabase (Hugging Face / VM).
- `Dockerfile.collector`: the hosted minute collector (`deploy/systemd/cn340-settrade.service`).

Build them from the repository root, so the ignore file next to each Dockerfile applies:

```bash
docker build -f deploy/legacy/Dockerfile .
docker build -f deploy/legacy/Dockerfile.collector .
```
