FROM python:3.12-slim

# Systemuser + Laufzeitverzeichnis (INSTALL.md §2/§3)
RUN useradd --system --home /var/lib/mcp-gateway mcp-gateway \
    && mkdir -p /var/lib/mcp-gateway/skills \
    && chown -R mcp-gateway:mcp-gateway /var/lib/mcp-gateway \
    && chmod 750 /var/lib/mcp-gateway

# Code nach /opt/mcp-gateway (root-owned, wie im systemd-Betrieb)
WORKDIR /opt/mcp-gateway

# Dependencies zuerst (Layer-Caching)
COPY requirements.txt ./
RUN python -m venv .venv \
    && .venv/bin/pip install --no-cache-dir -r requirements.txt

COPY gateway.py audit.py webapp.py config.py auth_store.py mcp_server.py mcp_context.py \
     main.py agent_settings.py skills_agent.py llm_client.py docs_agent.py ./
COPY routes/ routes/
COPY templates/ templates/
COPY static/ static/
COPY examples/ examples/
COPY docs/ docs/
COPY LICENSE THIRD_PARTY_LICENSES.md README.md ./

# Skills nach /var/lib/mcp-gateway/skills (ohne vorhandene Dateien zu überschreiben)
COPY skills/ /tmp/skills/
RUN cp -rn /tmp/skills/. /var/lib/mcp-gateway/skills/ \
    && chown -R mcp-gateway:mcp-gateway /var/lib/mcp-gateway/skills \
    && chmod -R 750 /var/lib/mcp-gateway/skills \
    && rm -rf /tmp/skills

# Laufzeitdateien anlegen (0600, Service-User) + config aus Vorlage (INSTALL.md §3)
RUN touch /var/lib/mcp-gateway/users.json \
          /var/lib/mcp-gateway/sessions.json \
          /var/lib/mcp-gateway/tool_state.json \
          /var/lib/mcp-gateway/audit.log \
          /var/lib/mcp-gateway/agent_settings.db \
          /var/lib/mcp-gateway/gateway.log \
    && cp examples/config.example.json /var/lib/mcp-gateway/config.json \
    && chown -R mcp-gateway:mcp-gateway /var/lib/mcp-gateway \
    && chmod 600 /var/lib/mcp-gateway/*.json /var/lib/mcp-gateway/*.db \
                 /var/lib/mcp-gateway/*.log

# Umgebungsvariablen wie in mcp-gateway.service
ENV PYTHONUNBUFFERED=1 \
    MCP_GATEWAY_CONFIG=/var/lib/mcp-gateway/config.json \
    MCP_GATEWAY_USERS=/var/lib/mcp-gateway/users.json \
    MCP_GATEWAY_SESSION=/var/lib/mcp-gateway/sessions.json \
    MCP_GATEWAY_TOOL_STATE=/var/lib/mcp-gateway/tool_state.json \
    MCP_GATEWAY_AUDIT=/var/lib/mcp-gateway/audit.log \
    MCP_GATEWAY_AGENT_DB=/var/lib/mcp-gateway/agent_settings.db \
    MCP_GATEWAY_SKILLS_DIR=/var/lib/mcp-gateway/skills

EXPOSE 8765

USER mcp-gateway

CMD ["/opt/mcp-gateway/.venv/bin/python", "/opt/mcp-gateway/main.py"]
