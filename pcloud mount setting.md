# pCloud の Ubuntu フォルダを WSL2 Ubuntu にマウントする手順

この手順は、pCloud 全体ではなく pCloud 上の `Ubuntu` フォルダだけを、WSL2 の Ubuntu 24.04 上で `~/pcloud` にマウントするためのものです。

想定:

- Windows 側では pCloud が `P:` ドライブとして認識済み
- WSL2 の Ubuntu 24.04 を使用
- rclone は Ubuntu 側で使用
- rclone の remote 名は `pcloud`
- pCloud 側に `Ubuntu` フォルダがある
- Ubuntu 側のマウント先は `~/pcloud`

## 1. rclone の remote 名を確認する

Ubuntu 側で実行します。

```bash
rclone listremotes
```

`pcloud:` が表示されれば、この手順のコマンドをそのまま使えます。

remote 名が違う場合は、以降の `pcloud:Ubuntu` の `pcloud` 部分を自分の remote 名に置き換えてください。

## 2. pCloud 側の Ubuntu フォルダを確認する

```bash
rclone lsd pcloud:
```

`Ubuntu` が表示されることを確認します。

フォルダ名が違う場合は、以降の `pcloud:Ubuntu` の `Ubuntu` 部分を実際のフォルダ名に置き換えてください。

## 3. 手動でマウントを試す

まずマウント先を作ります。

```bash
mkdir -p ~/pcloud
```

次に、pCloud の `Ubuntu` フォルダだけを `~/pcloud` にマウントします。

```bash
rclone mount pcloud:Ubuntu ~/pcloud \
  --vfs-cache-mode writes \
  --vfs-cache-max-size 20G
```

このコマンドを実行しているターミナルは開いたままにします。

別の Ubuntu ターミナルで確認します。

```bash
ls ~/pcloud
```

問題なく見えれば OK です。

手動マウントを止める場合は、`rclone mount` を実行しているターミナルで `Ctrl+C` を押します。

## 4. systemd user service を作る

Ubuntu 起動時に自動マウントされるように、ユーザーサービスを作ります。

```bash
mkdir -p ~/.config/systemd/user
nano ~/.config/systemd/user/rclone-pcloud.service
```

次の内容を保存します。

```ini
[Unit]
Description=Mount pCloud Ubuntu folder with rclone
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
ExecStart=/usr/bin/rclone mount pcloud:Ubuntu /home/ubuntu/pcloud --vfs-cache-mode writes --vfs-cache-max-size 20G
ExecStop=/bin/fusermount3 -u /home/ubuntu/pcloud
Restart=on-failure
RestartSec=10

[Install]
WantedBy=default.target
```

注意:

- systemd の service ファイルでは `~` ではなく絶対パスを書くのが安全です。
- ユーザー名が `ubuntu` ではない場合は、`/home/ubuntu/pcloud` を自分のホームパスに置き換えてください。
- 自分のホームパスは次で確認できます。

```bash
echo "$HOME"
```

## 5. サービスを有効化して起動する

```bash
systemctl --user daemon-reload
systemctl --user enable --now rclone-pcloud.service
```

失敗履歴が残っている場合は、次のようにリセットしてから再起動します。

```bash
systemctl --user reset-failed rclone-pcloud.service
systemctl --user restart rclone-pcloud.service
```

## 6. 状態を確認する

```bash
systemctl --user status rclone-pcloud.service
```

マウント内容を確認します。

```bash
ls ~/pcloud
```

ログをリアルタイムで見る場合:

```bash
journalctl --user -u rclone-pcloud.service -f
```

## 7. よくあるエラー

### mountpoint does not exist

例:

```text
Fatal error: failed to mount FUSE fs: mountpoint does not exist: /pcloud
```

これは service ファイルで指定しているマウント先ディレクトリが存在しないときに出ます。

今回のマウント先は `~/pcloud` なので、service ファイル内のパスが `/pcloud` ではなく `/home/ubuntu/pcloud` になっているか確認してください。

そのうえで、ディレクトリを作ります。

```bash
mkdir -p ~/pcloud
systemctl --user reset-failed rclone-pcloud.service
systemctl --user restart rclone-pcloud.service
```

### Permission denied

FUSE や AppArmor の制限で失敗する場合があります。

Ubuntu 24.04 で `fusermount3` の権限エラーが出る場合は、必要に応じて次を試します。

```bash
sudo apt install apparmor-utils
sudo aa-disable /usr/bin/fusermount3
```

## 8. サービスを止める

一時停止:

```bash
systemctl --user stop rclone-pcloud.service
```

自動起動も無効化:

```bash
systemctl --user disable --now rclone-pcloud.service
```

手動でアンマウントする場合:

```bash
fusermount3 -u ~/pcloud
```

## 9. WSL2 起動時について

この systemd user service は、Ubuntu ディストリビューションが起動したときに動きます。

Windows 起動直後に WSL2 自体がまだ起動していない場合は、まだマウントされません。Windows ログイン時点で WSL2 も起動したい場合は、Windows のタスクスケジューラで次のようなコマンドを実行するタスクを作るとよいです。

```powershell
wsl -d Ubuntu-24.04
```

## 10. 重要なポイント

- `pcloud:` だと pCloud 全体を対象にします。
- `pcloud:Ubuntu` だと pCloud 内の `Ubuntu` フォルダだけを対象にします。
- マウントしただけで pCloud 上の全ファイルが一括ダウンロードされるわけではありません。
- ただし、全体をマウントすると見える範囲が広くなるので、今回のようにサブフォルダを指定するのが安全です。
