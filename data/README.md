---
language:
  - en
pretty_name: Ops Agent Mock Data
size_categories:
  - n<1K
configs:
  - config_name: articles
    data_files: articles.jsonl
  - config_name: services
    data_files: services.jsonl
---

# Ops Agent Mock Data

Mock data for an operations-assistant agent harness. Everything here is invented: no real systems,
companies or people.

| Config | Rows | Fields | Used by |
|---|---|---|---|
| `articles` | 8 | `id` (int), `title` (string), `content` (string) | `search_knowledge_base` |
| `services` | 5 | `service_name` (string), `status` (`operational`, `degraded` or `down`) | `get_service_status` |

`create_incident` has no data file: it writes incidents and does not read any.

```python
from datasets import load_dataset

articles = load_dataset("hieuwork/ops-agent-mock-data", "articles", split="train")
services = load_dataset("hieuwork/ops-agent-mock-data", "services", split="train")
```
