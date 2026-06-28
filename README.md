# pcloud-sync-manager

`pcloud-sync-manager` は、JSONで定義した複数のローカルフォルダを、指定周期で `~/pcloud` 配下へ同期するための小さな常駐サービスです。

pCloud をNASの代わりとして使う場合でも、アプリ本体のデータ置き場をpCloudマウント直下にするのではなく、ローカルディスクを正とし、pCloudをバックアップ/同期先にする方針を想定しています。

## 方針

- ローカルのサービスはローカルSSD/通常ディスク上で動かす。
- pCloudはバックアップ先として扱う。
- 同期対象、同期先、周期は `config.json` にまとめる。
- サーバー起動時は systemd user service で自動起動する。

## 注意

PostgreSQL、Redis、SQLiteなど、動作中に複数ファイルを書き換えるサービスのデータディレクトリをそのまま同期すると、バックアップとして一貫しない可能性があります。

DB系は次のどちらかがおすすめです。

- dumpやsnapshotをローカルのバックアップ用ディレクトリに出力し、そのディレクトリをこのツールでpCloudへ同期する。
- サービス公式のバックアップ機能、WAL、RDB、AOF rewrite、スナップショットなどを使ってから同期する。

このツールは「指定フォルダを指定周期でrclone同期する」汎用部品です。DBの整合性確保そのものは各サービス側のバックアップ方式に任せる設計です。

## インストール

WSL2 Ubuntu側で実行します。

```bash
cd pcloud-sync-manager
chmod +x install.sh
./install.sh
```

インストール先:

- アプリ: `~/.local/opt/pcloud-sync-manager`
- 設定: `~/.config/pcloud-sync-manager/config.json`
- systemd unit: `~/.config/systemd/user/pcloud-sync-manager.service`

## 設定

```bash
nano ~/.config/pcloud-sync-manager/config.json
```

例:

```json
{
  "log_level": "INFO",
  "max_workers": 2,
  "defaults": {
    "mode": "copy",
    "dry_run": true,
    "run_on_start": true,
    "require_mount": true,
    "mount_check": "/home/ubuntu/pcloud",
    "rclone_bin": "/usr/bin/rclone"
  },
  "jobs": [
    {
      "name": "my-service-uploads",
      "source": "/srv/my-service/uploads",
      "destination": "/home/ubuntu/pcloud/backups/my-service/uploads",
      "interval": "5m"
    },
    {
      "name": "redis-backup-files",
      "source": "/var/backups/redis",
      "destination": "/home/ubuntu/pcloud/backups/redis",
      "interval": "1d"
    }
  ]
}
```

### 重要な設定

- `source`: 同期元のローカルディレクトリ
- `destination`: 同期先のpCloud配下ディレクトリ
- `interval`: 同期周期。例: `30s`, `5m`, `1h`, `1d`
- `mode`: `copy` または `sync`
- `dry_run`: `true` の間は実際には変更しない
- `require_mount`: `true` の場合、pCloudマウントがないと同期しない
- `mount_check`: `~/pcloud` の実パス。通常は `/home/ubuntu/pcloud`

### copy と sync

- `copy`: 追加/更新だけ行い、同期先にしかないファイルは消しません。最初はこちらがおすすめです。
- `sync`: 同期先を同期元と同じ状態にします。同期元で消えたファイルは同期先でも消えます。

`sync` を使う場合は、必ず先に `dry_run: true` でログを確認してください。

## 手動テスト

まずは1回だけ実行します。

```bash
~/.local/opt/pcloud-sync-manager/pcloud_sync_manager.py \
  --config ~/.config/pcloud-sync-manager/config.json \
  --once
```

または systemd 経由で起動します。

```bash
systemctl --user start pcloud-sync-manager.service
journalctl --user -u pcloud-sync-manager.service -f
```

ログを見て問題なければ、`config.json` の `dry_run` を `false` に変更します。

## サーバー起動時に自動で動かす

サービスを有効化します。

```bash
systemctl --user daemon-reload
systemctl --user enable --now pcloud-sync-manager.service
```

WSL/Ubuntuのユーザーサービスをログインなしでも起動させたい場合は、lingerを有効にします。

```bash
sudo loginctl enable-linger "$USER"
```

確認:

```bash
systemctl --user status pcloud-sync-manager.service
systemctl --user is-enabled pcloud-sync-manager.service
journalctl --user -u pcloud-sync-manager.service -n 100 --no-pager
```

停止:

```bash
systemctl --user stop pcloud-sync-manager.service
```

自動起動を無効化:

```bash
systemctl --user disable --now pcloud-sync-manager.service
```

## pCloudマウントサービスとの関係

このunitは、以前作った `rclone-pcloud.service` を起動対象に含めています。

```ini
After=network-online.target rclone-pcloud.service
Wants=network-online.target rclone-pcloud.service
```

そのため、`rclone-pcloud.service` が存在していれば、pCloudマウント後に同期サービスが動きやすくなります。

ただし、マウントが失敗した場合でも誤ってローカルの `~/pcloud` に書き込まないように、各ジョブで `require_mount: true` と `mount_check` を設定しておくのが大事です。

## GitHubで管理する

GitHub CLIを使う場合:

```bash
git init
git add .
git commit -m "Initial pCloud sync manager"
gh repo create pcloud-sync-manager --private --source=. --remote=origin --push
```

すでにGitHub上に空のリポジトリを作ってある場合:

```bash
git init
git add .
git commit -m "Initial pCloud sync manager"
git branch -M main
git remote add origin git@github.com:YOUR_NAME/pcloud-sync-manager.git
git push -u origin main
```

`config.json` はローカル環境のパスを含むので、リポジトリには入れず、`config.example.json` だけを管理します。

## 設定例: Redis

Redisの実データディレクトリを直接同期するのではなく、Redisのバックアップ出力先を作って、それを同期します。

例:

```json
{
  "name": "redis-backups",
  "source": "/var/backups/redis",
  "destination": "/home/ubuntu/pcloud/backups/redis",
  "interval": "1d",
  "mode": "copy"
}
```

## 設定例: アプリのアップロードファイル

```json
{
  "name": "app-uploads",
  "source": "/srv/app/uploads",
  "destination": "/home/ubuntu/pcloud/backups/app/uploads",
  "interval": "5m",
  "mode": "copy",
  "exclude": [
    "*.tmp",
    "cache/**"
  ]
}
```
