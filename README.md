# Smart Video Compressor

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

Ferramenta em Python para comprimir vídeos pesados em diversos formatos (**MKV, MP4, MOV, AVI, WEBM, M4V, TS, FLV** — incluindo Blu-ray 1080p com áudio FLAC de ~1,5–2,2 GB, especiais de 1 hora ou filmes) usando **escalonamento automático inteligente de tamanho por duração e resolução** (**~6,3 MB/min @ 1080p** por padrão — gerando **~158–164 MB** em episódios de 24–25 min e **~370 MB** em especiais de 58 min).

A saída é gerada em **MKV** otimizado (AV1 / H.265 / H.264) para manter a resolução original, alta qualidade visual e preservar integralmente legendas estilizadas, fontes embutidas e capítulos.

---

## Principais recursos

- **Escalonamento automático por duração e resolução (padrão):** calcula automaticamente o tamanho ideal para cada arquivo da pasta `input/` (mesmo misturando episódios de 24 min, OVAs curtos, especiais de 58 min e filmes de 2h na mesma fila):
  - **Proporcional à duração (`--mb-per-min 6.3`):** mantém sempre a mesma nitidez (~710 kbps em AV1 1080p + áudio 128 kbps) sem espremer vídeos longos nem desperdiçar espaço em vídeos curtos.
  - **Ajuste automático pela resolução (mantendo a resolução base):** vídeos em **720p** ou **SD (480p)** mantêm sua resolução original e têm o tamanho reduzido proporcionalmente (`0,65x` em 720p, `0,45x` em SD), enquanto **1440p** (`1,35x`) e **4K** (`1,75x`) recebem bitrate proporcional para não perder nitidez.
  - **Legendas, fontes e dual-áudio à parte:** lê o tamanho real das legendas (`ASS`/`SSA`), fontes (`TTF`/`OTF`) e todas as faixas de áudio para que nenhum deles "roube" qualidade da imagem.
  - **Proteção anti-inchaço:** se o vídeo de entrada já for mais compacto que o alvo calculado, limita o alvo automaticamente para não aumentar o tamanho do arquivo.
  - **Modo fixo opcional:** basta informar `--target-mb 160` se quiser travar todos os arquivos em um tamanho exato.
- **Modo GPU NVIDIA (NVENC) com AV1 por padrão:** usa o chip dedicado NVENC (`av1_nvenc`, `preset p7`, `tune hq`, `CBR + multipass fullres + buffer VBV de 4s + spatial/temporal AQ`) — cerca de **8x–15x mais rápido** que via CPU, muito silencioso e com excelente nitidez em bitrates baixos.
- **Fallback automático inteligente:**
  - Placas **RTX série 40+** → usa `av1_nvenc` (AV1 em hardware).
  - Placas **GTX 16xx / RTX 20xx / RTX 30xx** (sem AV1 em hardware) → muda automaticamente para `hevc_nvenc` (H.265 em hardware).
  - **Sem placa NVIDIA** (vídeo integrado, AMD ou Intel) → muda automaticamente para CPU (`libx265` 2-pass).
- **Operação silenciosa:** limita as threads de CPU por worker (`4` por padrão na GPU) e roda o FFmpeg com prioridade reduzida (`BELOW_NORMAL`) no Windows, evitando picos de 100% na CPU que disparam as ventoinhas.
- **Conversão simultânea (`--workers`):** processa **2 arquivos em paralelo** por padrão na GPU (ajustável para `1`, `2`, `3`...) e **1 por vez** na CPU.
- **Fila dinâmica automática + `--watch`:** você pode adicionar novos vídeos na pasta `input/` **enquanto a conversão já está rodando** — o script detecta o arquivo novo, aguarda 2 segundos de estabilidade (para garantir que a cópia/download terminou), atualiza a fila ao vivo e já coloca um worker para convertê-lo.
- **Preservação completa de MKV:** mantém faixas de legenda (`ASS`/`SSA`/`SRT`), fontes embutidas e capítulos, convertendo áudio pesado (FLAC) para AAC ou Opus.
- **Painel visual ao vivo no terminal (`rich`):** mostra fila geral, barras independentes por worker, posição atual (`mm:ss`), velocidade (`x`), FPS, MB já gerados, bitrate, tempo restante (`ETA`) e tabela resumo no final com total de espaço economizado.
- **Segurança contra falhas:** grava primeiro em `.tmp.mkv` e só renomeia ao concluir; pula arquivos já existentes em `output/` (exceto com `--overwrite`); encerra processos FFmpeg de forma limpa ao apertar `Ctrl+C`.

---

## Requisitos de Hardware

| Componente | Setup Mínimo (uso via CPU ou GPU antiga) | Setup Recomendado (rápido, silencioso e multi-worker) |
| --- | --- | --- |
| **Processador (CPU)** | 4 núcleos / 8 threads *(ex.: Core i5 8ª gen / Ryzen 5 2600)* | 6–8 núcleos / 12–16 threads *(ex.: Ryzen 5 5600 / Ryzen 7 5700X / Core i5 12ª+ gen)* |
| **Memória RAM** | 8 GB | 16 GB ou mais *(32 GB+ ideal para 3+ workers simultâneos)* |
| **Placa de vídeo (GPU)** | Opcional *(vídeo integrado funciona via modo CPU)* | **NVIDIA GeForce RTX série 40+** com 8+ GB VRAM *(AV1 + H.265 em hardware)* ou **GTX 16xx / RTX 20xx–30xx** *(H.265 em hardware)* |
| **Armazenamento** | HD ou SSD com ~5 GB livres para entrada e saída | **SSD NVMe** *(evita gargalo de leitura/escrita com 2–3 vídeos simultâneos)* |
| **Sistema / Software** | Windows 10/11 (64-bit), Linux ou macOS • Python 3.10+ | Windows 10/11 (64-bit) • Python 3.10+ • Driver NVIDIA 550+ |

---

## Condições de Uso por Perfil de Hardware

### 1. Para quem TEM placa de vídeo NVIDIA

#### Placas RTX série 40 ou superior (suporte a AV1 em hardware)
É o cenário ideal — máxima velocidade, máxima nitidez com escalonamento automático e PC silencioso:

```bash
# Padrão recomendado: AV1 na GPU, 2 arquivos simultâneos, tamanho automático (~6.3 MB/min @ 1080p), silencioso
python converter.py

# Rodar 3 arquivos simultâneos (mantendo o PC silencioso)
python converter.py --workers 3 --threads 3

# Automático mais compacto (~5 MB/min @ 1080p -> ~127 MB por episódio de 24 min)
python converter.py --mb-per-min 5.0

# Travar um tamanho fixo para todos os arquivos (desativa o escalonamento automático)
python converter.py --target-mb 160

# Usar H.265 em vez de AV1 (para TVs ou players mais antigos)
python converter.py --codec h265
```

- **Tempo médio estimado (episódio 1080p ~25 min):** ~2m30s efetivos por episódio com 2–3 workers.
- **Dica de silêncio:** com `--workers 2` (padrão) e `--threads 4`, o PC permanece muito silencioso mesmo em animes 10-bit (cuja decodificação é feita na CPU). Se quiser ruído mínimo absoluto, use `--workers 1`.

#### Placas GTX série 16 / RTX série 20 e 30 (sem AV1 em hardware, com H.265 NVENC)
Essas placas possuem excelente encoder **H.265 (`hevc_nvenc`)** em hardware, mas não possuem `av1_nvenc`:

```bash
# Pode rodar direto `python converter.py` (faz fallback automático para H.265 na GPU)
# ou já informar explicitamente:
python converter.py --codec h265
```

- **Mantenha o driver NVIDIA atualizado (550+)** para liberar múltiplas sessões simultâneas (`--workers 2` ou `3`).
- Se o driver for antigo e limitar sessões simultâneas, rode com `--workers 1`.

---

### 2. Para quem NÃO tem placa de vídeo dedicada (ou usa GPU AMD / Intel integrada)

O script funciona normalmente sem placa NVIDIA usando a **CPU (`libx265` em 2 passos)**. Se você rodar apenas `python converter.py`, ele detecta que o NVENC não está disponível e muda automaticamente para CPU — mas você pode ir direto ao ponto passando `--device cpu`:

```bash
# Modo CPU equilibrado (1 arquivo por vez, ótima qualidade em ~160 MB)
python converter.py --device cpu

# Modo CPU mais rápido (recomendado para vários episódios)
python converter.py --device cpu --preset fast

# Modo CPU silencioso (limita o uso da CPU para não disparar as ventoinhas)
python converter.py --device cpu --preset fast --threads 6

# Modo CPU mais leve e ainda mais nítido nos ~160 MB (reduz 1080p -> 720p)
python converter.py --device cpu --preset fast --height 720

# Máxima compatibilidade com TVs/aparelhos antigos (H.264)
python converter.py --device cpu --codec h264 --height 720
```

**Observações importantes para uso sem placa NVIDIA:**
- **Mantenha `--workers 1` (padrão na CPU):** o `libx265` já aproveita todos os núcleos do processador; rodar 2 ao mesmo tempo na CPU não reduz o tempo total e só aumenta temperatura e uso de RAM.
- **Tempo esperado:** bem maior que na GPU — geralmente entre **8 e 25 minutos por episódio** de ~25 min em 1080p (dependendo da CPU e do `--preset`).
- **Controle de temperatura/barulho:** como a conversão na CPU pode levar o processador a 100%, use `--threads N` com cerca de **metade das threads** da sua CPU (ex.: `--threads 4` em um 4c/8t, `--threads 6` em um 6c/12t ou `--threads 8` em um 8c/16t).
- **Codecs disponíveis na CPU:** `h265` (padrão, melhor eficiência) e `h264` (maior compatibilidade). O codec `av1` é exclusivo do modo GPU (`av1_nvenc`).

---

## Arquitetura e Estrutura do Projeto

O projeto segue uma **Arquitetura em Camadas com Ports & Adapters (Hexagonal pragmática)**, separando regras de negócio puras, adaptadores externos (FFmpeg/GPU/sistema de arquivos), orquestração da fila, interface visual e CLI.

```text
smart-video-compressor/
├── converter.py                      # Entrypoint fino (~14 linhas) -> mantém `python converter.py`
├── requirements.txt                  # Dependências Python (imageio-ffmpeg e rich)
├── .gitignore                        # Ignora vídeos de input/output e arquivos temporários
├── LICENSE                           # Licença MIT
├── README.md                         # Documentação completa
├── input/                            # Vídeos originais para converter (MP4, MKV, MOV, AVI...)
├── output/                           # Vídeos comprimidos gerados automaticamente em MKV
│
├── video_compressor/                 # Pacote principal modular
│   ├── __init__.py                   # Metadados e versão do pacote
│   ├── __main__.py                   # Permite executar com `python -m video_compressor`
│   │
│   ├── domain/                       # [Núcleo Puro] Sem I/O, sem FFmpeg, sem Rich
│   │   ├── constants.py              # Extensões, presets, tiers de resolução e defaults
│   │   ├── models.py                 # Dataclasses tipadas (ConversionConfig, MediaInfo, EncodingPlan, etc.)
│   │   ├── bitrate.py                # Escalonamento por duração/resolução e cálculo de bitrate
│   │   └── formatters.py             # Formatação pura (tempo, tamanho e redução %)
│   │
│   ├── infrastructure/               # [Adaptadores Externos] FFmpeg, GPU e sistema de arquivos
│   │   ├── filesystem.py             # Filtragem de vídeos e checagem de leitura segura
│   │   └── ffmpeg/
│   │       ├── discovery.py          # Busca ffmpeg/ffprobe, detecta GPU e fallback NVENC -> CPU
│   │       ├── probe.py              # Leitura de metadados (ffprobe JSON + fallback ffmpeg -i)
│   │       ├── commands.py           # Builders de comandos NVENC (GPU) e 2-Pass (CPU)
│   │       └── runner.py             # ProcessRegistry + execução com -progress pipe:1 e prioridade
│   │
│   ├── application/                  # [Casos de Uso] Orquestração desacoplada da UI
│   │   ├── observer.py               # Protocolo `ConversionObserver` (contrato engine <-> UI)
│   │   ├── processor.py              # `VideoProcessor`: converte 1 vídeo (skip, probe, plano, rename atômico)
│   │   └── queue_runner.py           # `DynamicQueueRunner`: pool de workers + fila dinâmica + --watch
│   │
│   ├── ui/                           # [Apresentação] Implementações do ConversionObserver
│   │   ├── rich_ui.py                # `RichObserver` + `MultiWorkerDashboard` + tabelas/painéis
│   │   └── plain_ui.py               # `PlainObserver` (saída limpa em texto puro `--plain`)
│   │
│   └── cli/                          # [Entrada] Argumentos e Composition Root
│       ├── parser.py                 # Parser `argparse` -> retorna `ConversionConfig` tipada
│       └── app.py                    # `main()` — instancia e conecta todas as camadas
│
└── tests/                            # Testes unitários automatizados (sem precisar de vídeo real)
    ├── test_bitrate.py               # Escalonamento, dual-áudio, resoluções, anti-inchaço e formatadores
    └── test_commands.py              # Builders de comando NVENC/CPU e parser de CLI
```

### Fluxo de dependências

```text
  cli/app.py  (Composition Root — conecta todas as camadas)
      │
      ├──► ui/ (rich_ui, plain_ui) ──┐
      │                              ├──► application/ (observer, processor, queue_runner)
      └──► infrastructure/ (ffmpeg) ─┘          │
                                                ▼
                                          domain/ (puro, sem dependências externas)
```

- **Regra de ouro:** `domain/` nunca importa `subprocess`, `rich`, `argparse` nem módulos externos; e `application/` nunca referencia `rich` nem `print()` diretamente — comunica-se apenas via `ConversionObserver`.
- **Fácil de evoluir:**
  - Adicionar novos encoders (ex.: **AMD AMF**, **Intel QSV** ou **SVT-AV1**) requer editar apenas `infrastructure/ffmpeg/commands.py` e `discovery.py`.
  - Criar uma nova interface (ex.: **GUI desktop** ou **API Web**) requer apenas implementar o protocolo `ConversionObserver` em `ui/`, sem alterar uma linha da engine.

### Executando os testes unitários

```powershell
python -m unittest discover -s tests -v
```

---

## Instalação

1. Certifique-se de ter **Python 3.10+** instalado.
2. Instale as dependências do projeto (já inclui o FFmpeg embutido via `imageio-ffmpeg` e a interface visual `rich`):

```powershell
pip install -r requirements.txt
```

> **Opcional (FFmpeg global no Windows):** se preferir instalar também `ffmpeg` e `ffprobe` no sistema:
> ```powershell
> winget install Gyan.FFmpeg
> ```
> O script detecta automaticamente o `ffmpeg` no `PATH`, em instalações do WinGet ou via `imageio-ffmpeg`.

---

## Como usar (passo a passo)

1. Coloque um ou mais arquivos de vídeo (`.mkv`, `.mp4`, `.mov`, `.avi`, `.webm`, `.m4v`, `.ts`, `.flv`) dentro da pasta `input/`.
2. Execute no terminal, dentro da pasta do projeto (tanto `converter.py` quanto o módulo `video_compressor` funcionam):

```bash
python converter.py
# ou:
python -m video_compressor
```

3. Acompanhe o painel visual com o progresso em tempo real. Os arquivos convertidos serão salvos automaticamente em `output/`.

### Fila dinâmica e modo `--watch`
- **Enquanto o script estiver convertendo**, você pode arrastar/colar mais vídeos dentro de `input/`. Assim que a cópia terminar (2 segundos sem mudança de tamanho), o novo arquivo entra automaticamente na fila (`+ Fila Novo arquivo detectado`).
- Para deixar o script aberto esperando novos arquivos continuamente (sem encerrar quando a fila acabar):

```bash
python converter.py --watch
```
*(Pressione `Ctrl+C` quando quiser encerrar. Combine com `--delete-input` para excluir automaticamente cada vídeo original de `input/` assim que sua conversão terminar com sucesso.)*

---

## Escalonamento Automático de Tamanho

Por padrão (`--mb-per-min 6.3`), o script calcula o tamanho ideal de **cada vídeo individualmente**, sem precisar alterar flags quando há arquivos de durações ou resoluções diferentes na mesma pasta `input/`:

### Por duração (referência 1080p, 1 áudio AAC 128 kbps + ~7 MB de legendas/fontes)

| Tipo de vídeo | Duração | Alvo automático aproximado |
| --- | ---: | ---: |
| Clipe / abertura | 3 min | ~26 MB |
| OVA curto | 12 min | ~83 MB |
| **Episódio padrão** | **24–25 min** | **~158–165 MB** |
| Episódio duplo / série | 45 min | ~291 MB |
| **Especial / OVA longo** | **58 min** | **~373 MB** |
| Filme | 120 min | ~763 MB |

### Por resolução (mantendo sempre a resolução original do vídeo)

| Resolução do vídeo (ou `--height`) | Fator aplicado ao vídeo | Episódio de 24 min *(aprox.)* |
| --- | ---: | ---: |
| **SD (480p ou menor)** | `0,45x` | ~88 MB |
| **HD (720p)** | `0,65x` | ~114 MB |
| **Full HD (1080p)** *(referência)* | `1,00x` | ~158 MB |
| **QHD (1440p)** | `1,35x` | ~204 MB |
| **4K (2160p)** | `1,75x` | ~255 MB |

> **Dica:** para episódios com **dual-áudio** (2 faixas), o script soma automaticamente ~23 MB extras por episódio de 24 min para a segunda faixa de áudio sem reduzir a qualidade da imagem. Se quiser forçar um tamanho fixo igual para tudo, passe `--target-mb <MB>`.

---

## Comparativo rápido de codecs

| Codec | Flag | Onde roda | Qualidade no padrão automático | Velocidade (RTX 40xx) | Compatibilidade |
| --- | --- | --- | --- | --- | --- |
| **AV1** | `--codec av1` *(padrão GPU)* | GPU RTX 40+ | Excelente *(melhor nitidez em bitrate baixo)* | Muito rápida | PC, VLC, MPC, celulares e TVs recentes |
| **H.265 (HEVC)** | `--codec h265` *(padrão CPU)* | GPU NVIDIA ou CPU | Muito boa | Rápida na GPU / lenta na CPU | Quase todos os players, celulares e TVs |
| **H.264 (AVC)** | `--codec h264` | GPU NVIDIA ou CPU | Boa *(recomendado com `--height 720`)* | Muito rápida | Universal (funciona até em aparelhos bem antigos) |

---

## Opções disponíveis (CLI)

| Opção | Padrão | Descrição |
| --- | --- | --- |
| `--input-dir` | `./input` | Pasta de entrada contendo os vídeos originais |
| `--output-dir` | `./output` | Pasta onde os vídeos convertidos serão salvos |
| `--mb-per-min` | `6.3` | Densidade alvo em MB/min para 1080p no modo automático (escala por duração, resolução base, faixas de áudio e legendas/fontes) |
| `--target-mb` | automático | Tamanho alvo **fixo** em MB para todos os arquivos (quando informado, desativa o escalonamento automático) |
| `--device` | `gpu` | Motor de codificação: `gpu` (NVIDIA NVENC) ou `cpu` (software 2-pass) |
| `--workers` | `2` (GPU) / `1` (CPU) | Quantidade de vídeos convertidos simultaneamente |
| `--codec` | `av1` (GPU) / `h265` (CPU) | Codec de vídeo: `av1`, `h265` ou `h264` |
| `--preset` | `p7` (GPU) / `medium` (CPU) | Qualidade × velocidade: `p1`–`p7` ou `fast`/`medium`/`slow` (mapeados automaticamente) |
| `--height` | original | Altura máxima em pixels (ex.: `720` converte `1080p → 720p` mantendo proporção) |
| `--audio-codec` | `aac` | Codec de áudio: `aac` (universal) ou `opus` (alta eficiência em bitrates baixos) |
| `--audio-bitrate` | `128` | Bitrate de áudio por faixa em kbps (ex.: `96` com `opus` libera mais bitrate para o vídeo) |
| `--threads` | `4` (GPU) / auto (CPU) | Limite de threads de CPU por worker (ajuda a manter o PC silencioso) |
| `--watch` | desativado | Mantém o script aberto monitorando `input/` continuamente (`Ctrl+C` para encerrar) |
| `--10bit` | desativado | Codifica em 10-bit (`av1`/`h265`; reduz *banding* em gradientes de animes) |
| `--no-subtitles` | desativado | Não copia faixas de legenda para o arquivo final |
| `--no-attachments` | desativado | Não copia anexos/fontes embutidas no MKV |
| `--overwrite` | desativado | Sobrescreve arquivos que já existem em `output/` |
| `--delete-input` | desativado | Exclui o arquivo original de `input/` após a conversão ser concluída e validada com sucesso *(nunca remove em caso de erro, cancelamento, skip ou `--dry-run`)* |
| `--dry-run` | desativado | Apenas exibe o cálculo de bitrate e os comandos FFmpeg sem converter |
| `--normal-priority` | desativado | Usa prioridade normal no Windows em vez de prioridade reduzida |
| `--plain` | desativado | Desativa a interface visual `rich` e usa saída simples de texto |

---

## Solução de problemas comuns

- **`Python não foi encontrado` (abre a Microsoft Store no Windows):**
  Desative os aliases de `python.exe` e `python3.exe` em **Configurações → Aplicativos → Configurações avançadas do aplicativo → Aliases de execução do aplicativo**, ou coloque a pasta do seu Python antes de `Microsoft\WindowsApps` no `PATH` do usuário e reabra o terminal.
- **Arquivo convertido não abre na TV antiga:**
  Reconverta usando `--codec h265` (ou `--codec h264 --height 720` para TVs muito antigas) junto com `--overwrite`.
- **Quer ainda mais nitidez ou arquivos ainda menores:**
  Ajuste `--mb-per-min` (ex.: `--mb-per-min 8.0` para qualidade extra ou `--mb-per-min 5.0` para arquivos mais compactos), ou use `--audio-codec opus --audio-bitrate 96` (áudio mais eficiente em menos espaço).

---

## Licença

Este projeto está licenciado sob a **Licença MIT** — consulte o arquivo [LICENSE](LICENSE) para mais detalhes.

```text
MIT License

Copyright (c) 2026 Bruno Oliveira

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```
