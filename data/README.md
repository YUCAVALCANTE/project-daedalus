# data

Dados brutos e derivados ficam fora do Git. Só os manifestos (`data/manifests/`) são versionados.

## BTS (v0.2)

```bash
pip install -e .
daedalus ingest bts                       # 2023-12 a 2025-01, o recorte de configs/data_sources/bts.yaml
daedalus ingest bts --inicio 2024-01 --fim 2024-03
daedalus ingest bts --offline             # não baixa nada; usa os ZIP que já estão em data/bronze/bts/zip/
```

| Caminho | Conteúdo | No Git? |
|---|---|---|
| `data/bronze/bts/zip/AAAA-MM.zip` | ZIP original do BTS, byte a byte | Não |
| `data/manifests/bts/AAAA-MM.json` | URL, data de aquisição, SHA-256, tamanho e licença do ZIP | **Sim** |
| `data/bronze/bts/parquet/ano=AAAA/mes=MM/parte.parquet` | Cópia tipada das colunas usadas; horários ainda locais e em texto | Não |

O comando é idempotente: se o ZIP existe e o SHA-256 confere com o manifesto, nada é baixado nem reescrito. Se o BTS
republicar um mês com outro conteúdo, ele para e avisa; aceitar a versão nova é uma decisão consciente (apagar o manifesto
antigo e commitar o novo). Um ZIP baixado pelo navegador pode ser colocado em `data/bronze/bts/zip/` e registrado com
`--offline`. Todo arquivo é gravado num temporário e só então renomeado, então uma interrupção nunca deixa arquivo pela metade.
