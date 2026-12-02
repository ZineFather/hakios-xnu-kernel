# Instalar o HackiOS no Galaxy A52s 5G (`a52sxq`)

Este é o caminho que existe **hoje** para colocar o HackiOS neste aparelho. Ele é curto e honesto:

| | |
|---|---|
| O que muda no aparelho | **só a partição `boot`** (64 MB). `/data`, `/system`, `/vendor`, tabela de partições, slot e bootloader ficam como estão |
| Como volta para o Android | flashando o ZIP de restauração (ou o `boot.img` original) |
| `fastboot boot` (RAM) | **não existe** neste aparelho: o bootloader da Samsung é Download/Odin |
| O que se vê no primeiro boot | a bandeira e o log do loader do HackiOS na tela |
| O que ainda **não** se vê | a tela inicial do Darwin: o loader precisa da identidade de um iPhone (veja abaixo) |

> ⚠️ Este é um port em desenvolvimento. Nenhum driver foi testado no A52s: tela, toque, teclas,
> bateria, GPU, som, câmera e Wi-Fi são todos `not tested`. Se o kernel travar, o aparelho fica na
> tela do HackiOS até você restaurar a `boot`.

## 1. O que você precisa

- **Bootloader destravado** (o seu já está) e **TWRP** funcionando no aparelho.
- O ZIP do instalador, que o workflow `.github/workflows/build-a52sxq.yml` publica em **Actions →
  a52sxq → Artifacts** (job `image`):
  - `HackiOS-a52sxq-install-TWRP.zip` — o instalador,
  - `HackiOS-a52sxq-restore-stock-boot-TWRP.zip` — para voltar ao Android,
  - `HackiOS-a52sxq-boot.tar` — o mesmo `boot.img`, para o Odin (modo Download),
  - `boot.img` — a imagem crua (para conferir, ou para `personalize`, abaixo).
- Bateria acima de 50%.

O instalador **salva** a sua `boot` atual em `/sdcard/HackiOS/boot-stock.img` antes de escrever. Guarde
esse arquivo (copie para o PC): é a volta ao Android.

## 2. Instalar (TWRP)

1. Copie `HackiOS-a52sxq-install-TWRP.zip` para o aparelho (memória interna ou cartão).
2. `adb reboot recovery` (ou Power + Volume Up) para entrar no TWRP.
3. **Install → HackiOS-a52sxq-install-TWRP.zip → Swipe to confirm.**
   O log mostra:
   ```
   saving the phone's boot partition to /sdcard/HackiOS/boot-stock.img
   writing HackiOS to /dev/block/by-name/boot
   the boot partition reads back as the image was written
   ```
4. **Reboot → System.** A tela do UEFI e depois a do loader do HackiOS aparecem.

Nada é apagado e o `/data` não é tocado: o Android continua ali, só não inicializa enquanto a `boot`
for a do HackiOS.

Se aparecer **`No Operating System Found!`** em vez da tela do HackiOS, o `boot.img` foi escrito mas o
UEFI dele não achou o loader: ele é o Mu-Silicium puro, que procura um sistema no armazenamento (este
aparelho não tem um ESP) e desiste. O UEFI do CI não é puro — `porting/tools/uefi_changes.py` faz as
duas mudanças que `Documentation/porting.md` passo 2 pede (o shim copia o payload para `0xAC000000`; o
boot manager inicia o `loader.efi` dele) —, então um `boot.img` gerado antes dessas mudanças dá
exatamente essa tela. Volte ao Android com o ZIP de restauração e flash o pacote de um build novo.

## 3. Instalar (Odin, opcional)

Para quem prefere o modo Download, sem TWRP:

1. Aparelho em **Download mode** (Power + Volume Down + USB), abra o Odin.
2. Em **AP**, escolha `HackiOS-a52sxq-boot.tar`; **nada** em BL/CP/CSC. **Options → Auto Reboot**
   pode ficar ligado; **não** marque "Nand Erase" nem "Re-Partition".
3. **Start**. O Odin escreve a `boot` e reinicia no HackiOS.

Nesse caminho o backup automático **não** acontece: antes, no TWRP, guarde a `boot` original
(`dd if=/dev/block/by-name/boot of=/sdcard/boot-stock.img bs=4096`  <!-- hakios-declared-write: the
backup the OPTIONAL Odin route needs, taken by hand in TWRP's Terminal before Download mode -->),
ou tenha o `boot.img` da sua firmware à mão.

## 4. Ver o Darwin (tela inicial) e não só o loader

O loader diz ao Darwin em qual iPhone ele "está"; esse dado vem de um IPSW da Apple e **não** é
publicado. Uma imagem sem ele — a que o CI gera — para no loader, de propósito
(`Documentation/darwin26-boot.md`).

Com o seu IPSW descompactado (`darwin/tools/unpack.sh` deixa o `DeviceTree.bin` ao lado):

```sh
python3 tools/image.py build --board a52sxq \
    --kernel build/kernel/mach.development.bcm2837 --loader build/kernel/loader.efi \
    --identity /caminho/DeviceTree.bin
```

ou, sobre a imagem pronta do CI (funciona no Windows também, é só Python):

```sh
python tools/image.py personalize boot.img --identity DeviceTree.bin
python porting/tools/mkinstaller.py --boot boot-mine.img --out build/installer
```

Depois flash o ZIP gerado de novo. O kernel do CI já traz o board `a52sxq`; sem a identidade ele
não chega ao SpringBoard.

## 5. Voltar para o Android

No TWRP: **Install → HackiOS-a52sxq-restore-stock-boot-TWRP.zip**. Ele escreve
`/sdcard/HackiOS/boot-stock.img` de volta na `boot`. Se o backup não existir, flash a `boot` da sua
firmware pelo Odin.

## 6. O que o CI faz por você

O job `image` de `.github/workflows/build-a52sxq.yml`:

1. compila o kernel XNU (job `kernel`, runner macOS) e o loader UEFI (job `loader`);
2. compila o UEFI do Mu-Silicium para `a52sxq` (`porting/tools/build_uefi.sh`) — é ele que o
   bootloader da Samsung realmente inicia, e é o que faltava para existir imagem;
3. monta `boot.img` com `tools/image.py build` (o `uefi { }` do `board.dts` diz o `FD_BASE`, o
   tamanho e o header que esse UEFI usa);
4. empacota o instalador com `porting/tools/mkinstaller.py`.

Os artefatos expiram em 14 dias; o `boot.img` é reprodutível, então um build novo dá o mesmo
resultado.

## Limites, ditos na cara

- O pacote `a52sxq` do Mu-Silicium existe, mas o A52s não está na lista de aparelhos "ativos" do
  projeto: o UEFI pode não acender a tela de primeira. Se a tela ficar preta com o aparelho ligado,
  o log do próprio UEFI (USB/serial) é o próximo passo.
- Sem `fastboot boot`, "RAM boot" aqui significa: **a imagem roda da RAM, mas a `boot` precisou ser
  escrita** para o bootloader carregá-la. O reboot não volta sozinho ao Android.
- O driver de toque do A52s não foi identificado: mesmo com Darwin de pé, o aparelho é uma foto.
