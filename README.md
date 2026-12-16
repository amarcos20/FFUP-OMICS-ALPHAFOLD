# AlphaFold — Trabalho da UC Ómicas (2026/27)

Trabalho de grupo (FCUP/FFUP) sobre o AlphaFold: relatório escrito em Word e apresentação oral.
Grupo: Afonso Marcos, Pedro Afonso, Artur Anselmo.

**Apresentação e relatório:** https://amarcos20.github.io/FFUP-OMICS-ALPHAFOLD/
(← → navegar nos slides · ecrã inteiro · o site é igual aos PDFs)

## Conteúdo

| Caminho | O quê |
|---|---|
| `documentos/` | Apresentação, relatório e prompts em PDF (a fonte do site), apêndice SwissADME e `versoes-anteriores/` |
| `referencias/` | Artigo do AlphaFold 3 |
| `data/af2`, `data/af3` | Resultados do ColabFold e do AlphaFold Server (hemoglobina, ubiquitina, barnase-barstar) |
| `figures/` | Figuras e tabelas do trabalho |
| `apresentacao/build_pages.py` | Gera o site do Pages a partir dos PDFs |
| `docs/` | Site publicado no GitHub Pages (igual aos PDFs) |

## Gerar o site

O site é gerado a partir dos PDFs, por isso é igual a eles. Depois de alterar um PDF em `documentos/`:

```bash
python apresentacao/build_pages.py --out docs --title "AlphaFold: trabalho da UC Ómicas" \
  --slides documentos/Apresentacao_AlphaFold_Omicas.pdf --slides-title "Apresentação" \
  --doc documentos/Relatorio_AlphaFold_Omicas.pdf --doc-title "Relatório" \
  --download documentos/Apresentacao_AlphaFold_Omicas.pdf --download documentos/Relatorio_AlphaFold_Omicas.pdf --download documentos/Prompts.pdf
```

Requer `pdftoppm` e `pdfinfo` (poppler-utils).
