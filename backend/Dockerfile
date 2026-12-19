FROM python:3.14-slim

WORKDIR /app

# Install dependencies
# 注意：构建上下文是项目根目录（docker-compose.yml 的 context: .），
# 所以这里必须写 backend/requirements.txt，不能写 requirements.txt
COPY backend/requirements.txt .
# 本地/测试构建可传 --build-arg PIP_INDEX_URL=<镜像源>：本机到 pypi.org 的大包
# 元数据请求会超时（pillow 报 "from versions: none"），改用国内镜像即可。
# 生产镜像由 CI 构建，不传该参数，仍走官方 PyPI。
ARG PIP_INDEX_URL=https://pypi.org/simple
RUN pip install --no-cache-dir --index-url "${PIP_INDEX_URL}" -r requirements.txt

# 定时任务运行时（镜像内 cron，见 backend/crontab 与 docker-entrypoint.sh）：
#   - cron：Debian cron 守护进程，读取 /etc/cron.d/xqly-jobs
#   - tzdata：cron 按 /etc/localtime 调度（Python 侧另有 pip 的 tzdata）
#   - libpam-runtime / libpam-modules：slim 镜像不带 PAM 模块，缺了 cron 拉起
#     任务会报 `Module is unknown` 并静默失败（不是任务写错，是运行时缺件）
#   - git：uvx 从 git 源构建 MCP server（git+https://...）需要系统 git
# 只在最终层装、并清理 apt 列表，避免把构建缓存留在镜像里。
# DEBIAN_FRONTEND 必须显式给：tzdata 的 debconf 在无 TTY 的构建里可能等待输入
# 本地/测试构建可传 --build-arg APT_MIRROR=mirrors.aliyun.com 走国内源
# （本机直连 deb.debian.org 实测约 17 kB/s，apt 阶段要十几分钟）。
ARG APT_MIRROR=deb.debian.org
RUN sed -i "s#deb.debian.org#${APT_MIRROR}#g" /etc/apt/sources.list.d/debian.sources \
 && DEBIAN_FRONTEND=noninteractive apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
      cron tzdata libpam-runtime libpam-modules git ca-certificates \
 && rm -rf /var/lib/apt/lists/* \
 && ln -fs /usr/share/zoneinfo/Asia/Shanghai /etc/localtime \
 && echo "Asia/Shanghai" > /etc/timezone

# stdio MCP 运行时：uv/uvx（PyPI wheel 自带二进制）。镜像只提供运行时，不预装
# 具体 MCP server——管理员在后台用 uvx --from git+https://... <cmd> 接入任意
# uv 生态 server（首次构建慢，uv 缓存在容器内 ~/.cache/uv，二次启动秒级）。
RUN pip install --no-cache-dir --index-url "${PIP_INDEX_URL}" uv

# Copy application
COPY backend/ ./backend/

# 镜像内定时任务：随镜像版本发布（不再依赖宿主机 root crontab + docker exec）
COPY backend/crontab /etc/cron.d/xqly-jobs
# /etc/cron.d 下的文件必须 root 属主、非 world-writable，否则 cron 静默跳过
RUN chown root:root /etc/cron.d/xqly-jobs && chmod 0644 /etc/cron.d/xqly-jobs

# Create data directory
RUN mkdir -p /app/data

# 入口脚本：先拉起 cron 再 exec 主进程（CRON_ENABLED=0 可关闭）
COPY backend/docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh
RUN chmod 0755 /usr/local/bin/docker-entrypoint.sh

EXPOSE 5000

ENTRYPOINT ["/usr/local/bin/docker-entrypoint.sh"]
CMD ["python", "backend/run.py"]
