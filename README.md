# retrieval-production-starter

The files for the course *Retrieval 2: RAG in production* at pherwerz. Everything about the shop, its customers and its documents is invented.

You need Docker with Compose, 8 GB of memory and about 10 GB of free disk space. On Windows, work in the terminal of WSL 2.

```bash
docker compose up -d --build --wait
./shop reset 1
./shop search bola "What does the fast lane cost?"
```

`./shop` without anything behind it lists all commands. If port 8000 is taken, put `SHOP_PORT=8001` into a file `.env`.

| Folder or file | What it is |
| --- | --- |
| `shopdesk/` | the service: an API with FastAPI, a worker, and the commands of `./shop` |
| `sql/`, `db/` | the tables, the access rules and the three database roles |
| `docs/`, `feed/` | 402 documents of three branches, and five days of changes |
| `data/` | questions with labels, saved vectors, and saved replies |
| `tests/` | the leak tests |
| `practice/` | pictures of scans for module 2 |
| `patches/` | a change that you try out in module 8 |
| `housing/` | the documents and the proof script for the project |

**The replies in `data/` do not come from a model.** Contexts, rewrites, facts, answers and search turns were written for the course. The vectors are real. They were made with [bge-small-en-v1.5](https://huggingface.co/BAAI/bge-small-en-v1.5) and [bge-base-en-v1.5](https://huggingface.co/BAAI/bge-base-en-v1.5), both under the MIT licence. The files in `data/docling/` are real output of [Docling](https://github.com/docling-project/docling) 2.159.1, also under the MIT licence.

The passwords in `compose.yaml` and `db/roles.sql` are only for practice. The database can be reached only from inside, and the API only from your own computer.

When you are done, `docker compose down --volumes --rmi local` removes everything but this folder.

## Licence

The code and the invented data in this repository are under the MIT licence: see `LICENSE`. You may copy, change and publish them, as long as the notice stays.
