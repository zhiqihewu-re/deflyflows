"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { fetch } from "@/core/api/fetcher";
import { useAuth } from "@/core/auth/AuthProvider";
import { getBackendBaseURL } from "@/core/config";
import { MODELS_QUERY_KEY } from "@/core/models/hooks";

import { SettingsSection } from "./settings-section";

type Link = {
  id: string;
  revision: string;
  label: string;
  provider: string;
  base_url: string | null;
  enabled: boolean;
  has_key: boolean;
  catalog: string[];
  synced: string | null;
  partial: boolean;
  error: string | null;
};
type Binding = {
  name: string;
  model: string;
  connection_id: string;
  enabled: boolean;
  available: boolean;
  preferred: boolean;
  favorite: boolean;
  verified: boolean;
  tools: boolean;
  effort: boolean;
  overrides: Record<string, boolean>;
  detected: Record<string, boolean>;
  thinking: boolean;
  vision: boolean;
};
type Center = {
  connections: Link[];
  models: Binding[];
  yaml: string[];
  providers: { id: string; display_name: string }[];
};
type Usage = {
  name: string;
  agent: string;
  user: string;
  runs: number;
  calls: number;
  input: number;
  output: number;
  total: number;
  sub: number;
};
type Result = { id: string; revision: string; error?: string };
const labels: Record<string, string> = {
  "qwen-cn": "阿里云百炼 · 中国大陆",
  deepseek: "DeepSeek 官方",
  doubao: "火山引擎 · 方舟北京",
  "zhipu-cn": "智谱 GLM",
  siliconflow: "硅基流动",
  "openai-compatible": "自定义 OpenAI 兼容接口",
};
const errors: Record<string, string> = {
  authentication_failed: "凭证或权限异常",
  discovery_unsupported: "不支持目录，请手动添加",
  discovery_failed: "目录请求失败",
  partial_retained: "同步不完整，保留上次目录",
  timeout: "请求超时",
  rate_limited: "服务商限流",
  tool_call_missing: "未返回工具调用",
  connection_failed: "推理连接失败",
  response_limit: "超出响应限制",
  inconsistent_page: "分页数据不一致",
};
const field = "h-8 max-w-full rounded-md border bg-background px-2 text-sm";
const card = "rounded-xl border p-3 space-y-2";
async function api<T>(path = "", body?: object): Promise<T> {
  const r = await fetch(
    getBackendBaseURL() + "/api/managed-models/center" + path,
    body
      ? {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        }
      : { cache: "no-store" },
  );
  if (!r.ok) {
    const x = (await r.json().catch(() => null)) as { detail?: unknown } | null;
    throw new Error(
      typeof x?.detail === "string"
        ? x.detail
        : "操作失败，请检查连接信息或刷新页面",
    );
  }
  return r.json() as Promise<T>;
}
const message = (e: unknown) => (e instanceof Error ? e.message : "操作未完成");
export function ModelCenter() {
  const { user } = useAuth();
  const client = useQueryClient();
  const key = ["flows-center", user?.id];
  const query = useQuery({
    queryKey: key,
    queryFn: () => api<Center>(),
    retry: false,
  });
  const [tab, setTab] = useState(0),
    [busy, setBusy] = useState(""),
    [editing, setEditing] = useState<Link | "new" | null>(null);
  const [provider, setProvider] = useState("qwen-cn"),
    [filter, setFilter] = useState(""),
    [search, setSearch] = useState(""),
    [kind, setKind] = useState("全部");
  const [page, setPage] = useState(0),
    [manual, setManual] = useState(""),
    [checked, setChecked] = useState<string[]>([]),
    [results, setResults] = useState<string[]>([]);
  const stop = useRef(false);
  const [days, setDays] = useState(30),
    [person, setPerson] = useState(""),
    [agent, setAgent] = useState("");
  const usage = useQuery({
    queryKey: ["center-usage", user?.id, days],
    queryFn: () => api<Usage[]>("/usage?days=" + days),
    enabled: tab === 2,
  });
  if (!query.data)
    return (
      <p>
        {query.isError ? "无法加载连接，请重新打开设置" : "正在读取模型配置…"}
      </p>
    );
  const { connections, models, yaml, providers } = query.data;
  const links = connections.filter((x) => !filter || x.id === filter);
  const selected = connections.find((x) => x.id === filter);
  function reset() {
    setPage(0);
    setChecked([]);
    setResults([]);
  }
  function show(id: string) {
    setTab(1);
    setFilter(id);
    setSearch("");
    setKind("全部");
    reset();
  }
  async function work(title: string, fn: () => Promise<void>) {
    if (busy) return;
    setBusy(title);
    try {
      await fn();
    } catch (e) {
      toast.error(message(e));
    } finally {
      await Promise.all([
        query.refetch(),
        client.invalidateQueries({ queryKey: MODELS_QUERY_KEY }),
        client.invalidateQueries({ queryKey: ["managed-models"] }),
      ]);
      setBusy("");
    }
  }
  async function send(
    action: string,
    x: { id: string; revision: string },
    model = "",
    overrides?: Record<string, boolean>,
  ) {
    const res = await api<Result>("", {
      action,
      id: x.id,
      revision: x.revision,
      model,
      confirmed: action === "test" || action === "detect",
      overrides,
    });
    if (res.error) throw new Error(errors[res.error] ?? res.error);
    return res;
  }
  function action(a: string, x: Link, id = "") {
    if (
      (a === "delete" || a === "pause" || a === "disable") &&
      !window.confirm(
        "确认" +
          (a === "delete" ? "删除" : "停用") +
          "「" +
          (id || x.label) +
          "」？后续任务可能无法调用。",
      )
    )
      return;
    void work(a === "sync" ? "正在获取目录…" : "正在更新…", async () => {
      await send(a, x, id);
      if (a === "sync") show(x.id);
      if (a === "manual") {
        setSearch(id);
        setKind("全部");
        setPage(0);
        setManual("");
      } else {
        setPage(0);
      }
      setChecked([]);
      toast.success("已更新");
    });
  }
  const rows = links
    .flatMap((x) => {
      const bindings = new Map(
        models.filter((m) => m.connection_id === x.id).map((m) => [m.model, m]),
      );
      return [...new Set([...bindings.keys(), ...x.catalog])].map((id) => ({
        id,
        x,
        m: bindings.get(id),
        key: x.id + "/" + id,
      }));
    })
    .filter(
      ({ id, x, m }) =>
        (id + " " + x.label)
          .toLowerCase()
          .includes(search.trim().toLowerCase()) &&
        (kind === "全部" ||
          (kind === "收藏"
            ? m?.favorite
            : kind === "已启用"
              ? m?.available
              : !m?.available)),
    );
  const shown = rows.slice(page * 20, page * 20 + 20);
  const targets = rows.filter(
    (r) => checked.includes(r.key) && r.x.enabled && !r.m?.available,
  );
  const disabling = rows.filter(
    (r) => checked.includes(r.key) && r.m?.available,
  );
  function disableSelected() {
    if (
      !window.confirm(
        "将停用 " +
          disabling.length +
          " 个模型，可能影响智能体和定时任务。继续？",
      )
    )
      return;
    void work("正在批量停用…", async () => {
      const revisions = new Map(connections.map((x) => [x.id, x.revision]));
      for (const r of disabling) {
        const result = await send(
          "disable",
          { id: r.x.id, revision: revisions.get(r.x.id) ?? "" },
          r.id,
        );
        revisions.set(r.x.id, result.revision);
      }
      reset();
    });
  }
  function batch(list: typeof rows) {
    if (
      !list.length ||
      !window.confirm(
        "连接：" +
          [...new Set(list.map((r) => r.x.label))].join("、") +
          "\n将对 " +
          list.length +
          " 个模型逐一发送合成工具测试，每个模型最多 1 次推理，可能产生费用。通过后启用。继续？",
      )
    )
      return;
    stop.current = false;
    setResults([]);
    void work("测试中…", async () => {
      const revisions = new Map(connections.map((x) => [x.id, x.revision]));
      for (const [i, r] of list.entries()) {
        if (stop.current) break;
        setBusy("正在测试 " + (i + 1) + " / " + list.length);
        try {
          const res = await send(
            "test",
            { id: r.x.id, revision: revisions.get(r.x.id) ?? "" },
            r.id,
          );
          revisions.set(r.x.id, res.revision);
          setResults((v) => [...v, r.id + " · 已通过并启用"]);
          setChecked((v) => v.filter((k) => k !== r.key));
        } catch (e) {
          setResults((v) => [...v, r.id + " · " + message(e)]);
        }
      }
    });
  }
  const usageRows = (usage.data ?? []).filter(
    (r) =>
      (!person || person === r.user) &&
      (!agent || agent === r.agent) &&
      (!filter ||
        models.some((m) => m.name === r.name && m.connection_id === filter)) &&
      (!search ||
        (models.find((m) => m.name === r.name)?.model ?? r.name)
          .toLowerCase()
          .includes(search.toLowerCase())),
  );
  return (
    <SettingsSection
      title="大模型中心"
      description="管理员维护共享连接。获取目录不发送推理请求，模型测试可能产生费用。"
    >
      <div className="space-y-3 text-sm">
        <nav className="bg-muted flex gap-1 rounded-lg p-1">
          {["连接管理", "模型管理", "用量统计"].map((name, i) => (
            <Button
              key={name}
              size="sm"
              variant={tab === i ? "default" : "ghost"}
              disabled={!!busy}
              onClick={() => {
                setTab(i);
                setFilter("");
                setSearch("");
                setEditing(null);
                reset();
              }}
            >
              {name}
            </Button>
          ))}
        </nav>
        {busy && (
          <div role="status">
            {busy}{" "}
            {busy.includes("测试") && (
              <Button
                size="sm"
                onClick={() => {
                  stop.current = true;
                }}
              >
                停止后续测试
              </Button>
            )}
          </div>
        )}
        <fieldset disabled={!!busy} className="min-w-0 space-y-3">
          {tab === 0 && (
            <>
              {!editing ? (
                <Button
                  size="sm"
                  onClick={() => {
                    setProvider("qwen-cn");
                    setEditing("new");
                  }}
                >
                  ＋ 添加连接
                </Button>
              ) : (
                <form
                  key={editing === "new" ? "new" : editing.id}
                  className={card}
                  onSubmit={(e) => {
                    e.preventDefault();
                    const form = new FormData(e.currentTarget);
                    const edit = editing !== "new";
                    const raw = form.get("secret");
                    const secret = typeof raw === "string" ? raw.trim() : "";
                    if (
                      edit &&
                      secret &&
                      !window.confirm(
                        "替换密钥后旧目录将清空，所属模型需重新测试启用。确认替换？",
                      )
                    )
                      return;
                    const sync =
                      e.nativeEvent.submitter?.getAttribute(
                        "value",
                      ) === "sync";
                    void work(
                      sync ? "保存并获取目录…" : "正在保存…",
                      async () => {
                        const r = await api<Result>("", {
                          action: edit ? "edit" : "add",
                          id: edit ? editing.id : "",
                          revision: edit ? editing.revision : "",
                          label: form.get("label"),
                          provider,
                          api_key: secret || null,
                          base_url: form.get("url") ?? null,
                        });
                        setEditing(null);
                        toast.success("连接已保存");
                        if (sync) {
                          await send("sync", r);
                          show(r.id);
                        }
                      },
                    );
                  }}
                >
                  <label>
                    服务商
                    <select
                      className={field + " w-full"}
                      disabled={editing !== "new"}
                      value={provider}
                      onChange={(e) => setProvider(e.target.value)}
                    >
                      {Object.entries(labels).map(([id, name]) => (
                        <option key={id} value={id}>
                          {name}
                        </option>
                      ))}
                      <optgroup label="其他原生服务商">
                        {providers
                          .filter((p) => !labels[p.id])
                          .map((p) => (
                            <option key={p.id} value={p.id}>
                              {p.display_name}
                            </option>
                          ))}
                      </optgroup>
                    </select>
                  </label>
                  <Input
                    name="label"
                    required
                    maxLength={100}
                    aria-label="连接名称"
                    placeholder="连接名称，例如公司主账户"
                    defaultValue={editing === "new" ? "" : editing.label}
                  />
                  {provider === "openai-compatible" && (
                    <label>
                      密钥将发送至此地址，请核对主机
                      <Input
                        name="url"
                        type="url"
                        readOnly={editing !== "new"}
                        required
                        placeholder="https://api.example.com/v1"
                        defaultValue={
                          editing === "new" ? "" : (editing.base_url ?? "")
                        }
                      />
                    </label>
                  )}
                  <Input
                    name="secret"
                    aria-label="API Key"
                    type="password"
                    autoComplete="new-password"
                    required={
                      editing === "new" && provider !== "openai-compatible"
                    }
                    placeholder={
                      editing === "new" ? "API Key" : "替换 API Key，留空沿用"
                    }
                  />
                  <div className="flex flex-wrap gap-2">
                    <Button
                      size="sm"
                      type="button"
                      variant="ghost"
                      onClick={() => setEditing(null)}
                    >
                      取消
                    </Button>
                    <Button
                      size="sm"
                      variant="outline"
                      type="submit"
                      value="save"
                    >
                      仅保存
                    </Button>
                    {(editing === "new" || editing.enabled) && (
                      <Button size="sm" type="submit" value="sync">
                        保存并获取模型
                      </Button>
                    )}
                  </div>
                </form>
              )}
              {!connections.length && <p>尚未配置连接。</p>}
              {connections.map((x) => {
                const bound = models.filter((m) => m.connection_id === x.id);
                return (
                  <div key={x.id} className={card}>
                    <div className="flex justify-between gap-2">
                      <strong className="break-all">{x.label}</strong>
                      <span className="shrink-0">
                        {!x.enabled
                          ? "已停用"
                          : x.error
                            ? "目录异常"
                            : x.synced
                              ? "已同步"
                              : "未同步"}
                      </span>
                    </div>
                    <div className="text-muted-foreground">
                      {labels[x.provider] ?? x.provider} ·{" "}
                      {x.has_key ? "密钥已配置" : "无密钥"} · 启用{" "}
                      {bound.filter((m) => m.available).length} / 绑定{" "}
                      {bound.length}
                    </div>
                    {x.base_url && <p className="break-all">{x.base_url}</p>}
                    {x.synced && (
                      <p>
                        目录 {x.catalog.length} 项{" "}
                        {x.partial ? "（部分完成）" : ""} ·{" "}
                        {new Date(x.synced).toLocaleString()}
                      </p>
                    )}
                    {x.error && (
                      <p role="alert">{errors[x.error] ?? x.error}</p>
                    )}
                    {editing !== x && (
                      <div className="flex flex-wrap gap-1">
                        <Button
                          size="sm"
                          disabled={!x.enabled}
                          onClick={() => action("sync", x)}
                        >
                          获取模型
                        </Button>
                        <Button
                          size="sm"
                          variant="outline"
                          onClick={() => show(x.id)}
                        >
                          查看模型
                        </Button>
                        <Button
                          size="sm"
                          variant="ghost"
                          onClick={() => {
                            setEditing(x);
                            setProvider(x.provider);
                          }}
                        >
                          编辑
                        </Button>
                        <Button
                          size="sm"
                          variant="ghost"
                          onClick={() =>
                            action(x.enabled ? "pause" : "resume", x)
                          }
                        >
                          {x.enabled ? "停用" : "恢复"}
                        </Button>
                        {!x.enabled && !bound.length && (
                          <Button
                            size="sm"
                            variant="destructive"
                            onClick={() => action("delete", x)}
                          >
                            删除
                          </Button>
                        )}
                      </div>
                    )}
                  </div>
                );
              })}
              {yaml.length > 0 && <p>服务器只读模型 · {yaml.join("、")}</p>}
            </>
          )}
          {tab !== 0 && (
            <div className="flex flex-wrap gap-2">
              <select
                className={field}
                aria-label="所属连接"
                value={filter}
                onChange={(e) => {
                  setFilter(e.target.value);
                  reset();
                }}
              >
                <option value="">全部连接</option>
                {connections.map((x) => (
                  <option value={x.id} key={x.id}>
                    {x.label}
                  </option>
                ))}
              </select>
              <Input
                className="min-w-36 flex-1"
                placeholder="搜索模型 ID"
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value);
                  reset();
                }}
              />
            </div>
          )}
          {tab === 1 && (
            <>
              {selected?.partial && (
                <p role="alert">当前目录只获取了部分结果。</p>
              )}
              {selected ? (
                <div className="flex gap-2">
                  <Input
                    placeholder="模型 ID 或方舟接入点 ID"
                    value={manual}
                    onChange={(e) => setManual(e.target.value)}
                  />
                  <Button
                    size="sm"
                    disabled={!manual.trim()}
                    onClick={() => action("manual", selected, manual.trim())}
                  >
                    手动添加
                  </Button>
                </div>
              ) : (
                <p>选择单个连接后可手动添加模型。</p>
              )}
              <div className="flex flex-wrap gap-1">
                {["全部", "已启用", "未启用", "收藏"].map((k) => (
                  <Button
                    size="sm"
                    key={k}
                    variant={kind === k ? "secondary" : "ghost"}
                    onClick={() => {
                      setKind(k);
                      reset();
                    }}
                  >
                    {k}
                  </Button>
                ))}
              </div>
              <p>
                匹配 {rows.length} 项 · 已选 {targets.length + disabling.length}{" "}
                项 · 目录可见不代表有调用权限
              </p>
              <div className="flex flex-wrap gap-1">
                {[shown, rows].map((group, i) => (
                  <Button
                    key={i}
                    size="sm"
                    variant="outline"
                    onClick={() =>
                      setChecked([
                        ...new Set([
                          ...checked,
                          ...group.filter((r) => r.x.enabled).map((r) => r.key),
                        ]),
                      ])
                    }
                  >
                    {i ? "全部匹配" : "选择本页"}
                  </Button>
                ))}
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={() => setChecked([])}
                >
                  清空
                </Button>
                <Button
                  size="sm"
                  disabled={!targets.length}
                  onClick={() => batch(targets)}
                >
                  批量测试并启用 ({targets.length})
                </Button>
                {!!disabling.length && (
                  <Button size="sm" variant="outline" onClick={disableSelected}>
                    批量停用 ({disabling.length})
                  </Button>
                )}
              </div>
              {!!results.length && (
                <div role="status" className="max-h-36 overflow-auto">
                  {results.map((s, i) => (
                    <p key={i}>{s}</p>
                  ))}
                </div>
              )}
              {shown.map((r) => {
                const { id, x, m } = r;
                return (
                  <div className={card} key={r.key}>
                    <label className="flex items-start gap-2 break-all">
                      <input
                        type="checkbox"
                        disabled={!x.enabled}
                        checked={checked.includes(r.key)}
                        onChange={(e) =>
                          setChecked(
                            e.target.checked
                              ? [...checked, r.key]
                              : checked.filter((k) => k !== r.key),
                          )
                        }
                      />
                      <strong>{id}</strong>
                    </label>
                    <p className="text-muted-foreground">
                      {x.label} ·{" "}
                      {!x.enabled
                        ? "连接已停用"
                        : m?.available
                          ? "已启用"
                          : "未启用"}{" "}
                      {m?.verified ? "· 工具已验证" : ""}{" "}
                      {m?.thinking ? "· 思考" : ""} {m?.vision ? "· 视觉" : ""}{" "}
                      {m?.preferred ? "· 默认" : ""}{" "}
                      {m && x.synced && !x.partial && !x.catalog.includes(id)
                        ? "· 本次目录未返回"
                        : ""}
                    </p>
                    {m?.available && (
                      <details className="my-2 rounded border p-2">
                        <summary className="cursor-pointer">
                          能力设置 · {m.thinking ? "Pro" : "闪速"} {m.tools && "· Ultra"}
                        </summary>
                        {(["tools", "thinking", "vision", "effort"] as const).map((k) => (
                          <label key={k} className="my-2 flex items-center justify-between gap-2">
                            <span>
                              {{tools:"工具调用", thinking:"深度思考", vision:"图片理解", effort:"推理强度"}[k]}
                              {m[k] ? " · 开" : " · 关"}
                              {m.overrides[k] !== undefined ? "（手动）" :
                                m.detected[k] || (k === "tools" && m.verified) ? "（已验证）" : "（预设）"}
                            </span>
                            <select className="bg-background rounded border p-1"
                              value={String(m.overrides[k] ?? "auto")}
                              disabled={!!busy}
                              onChange={(e) => {
                                const next = {...m.overrides};
                                if (e.target.value === "auto") delete next[k];
                                else next[k] = e.target.value === "true";
                                void work("保存能力设置…", async () => {
                                  await send("capabilities", x, id, next);
                                });
                              }}>
                              <option value="auto">自动</option>
                              {k !== "effort" && <option value="true">开启</option>}
                              <option value="false">关闭</option>
                            </select>
                          </label>
                        ))}
                        <p className="text-muted-foreground">修改立即保存。自动优先使用验证结果。推理强度依照服务商协议。手动开启不保证模型支持。</p>
                        <Button size="sm" variant="outline" disabled={!!busy}
                          onClick={() => {
                            if (window.confirm(id + " 将发送一次思考和一次合成图片测试，可能收费。仅记录成功项，保留手动设置。继续吗？"))
                              void work("正在验证思考与图片理解…", async () => {
                                await send("detect", x, id);
                                toast.success("检测结束，请核对已验证标记");
                              });
                          }}>测试思考与图片理解</Button>
                      </details>
                    )}
                    <div className="flex flex-wrap gap-1">
                      {m?.available ? (
                        <>
                          <Button
                            size="sm"
                            variant="outline"
                            disabled={m.preferred}
                            onClick={() => action("default", x, id)}
                          >
                            设为默认
                          </Button>
                          <Button
                            size="sm"
                            variant="ghost"
                            onClick={() => action("disable", x, id)}
                          >
                            停用
                          </Button>
                        </>
                      ) : (
                        <Button
                          size="sm"
                          disabled={!x.enabled}
                          onClick={() => batch([r])}
                        >
                          测试并启用
                        </Button>
                      )}
                      {m ? (
                        <Button
                          size="sm"
                          variant="ghost"
                          onClick={() => action("favorite", x, id)}
                        >
                          {m.favorite ? "★ 取消收藏" : "☆ 收藏"}
                        </Button>
                      ) : (
                        <Button
                          size="sm"
                          variant="ghost"
                          onClick={() => action("manual", x, id)}
                        >
                          加入候选
                        </Button>
                      )}
                    </div>
                  </div>
                );
              })}
              <div className="flex items-center justify-between">
                <Button
                  size="sm"
                  variant="outline"
                  disabled={!page}
                  onClick={() => setPage(page - 1)}
                >
                  上一页
                </Button>
                {page + 1} / {Math.max(1, Math.ceil(rows.length / 20))}
                <Button
                  size="sm"
                  variant="outline"
                  disabled={(page + 1) * 20 >= rows.length}
                  onClick={() => setPage(page + 1)}
                >
                  下一页
                </Button>
              </div>
            </>
          )}
          {tab === 2 && (
            <>
              <div className="flex flex-wrap gap-2">
                <select
                  className={field}
                  value={days}
                  onChange={(e) => {
                    setDays(Number(e.target.value));
                    setPerson("");
                    setAgent("");
                  }}
                >
                  {[1, 7, 30, 90].map((n) => (
                    <option key={n} value={n}>
                      近 {n} 天
                    </option>
                  ))}
                </select>
                <select
                  className={field}
                  value={person}
                  onChange={(e) => setPerson(e.target.value)}
                >
                  <option value="">全部用户</option>
                  {[...new Set(usage.data?.map((r) => r.user))].map((v) => (
                    <option key={v}>{v}</option>
                  ))}
                </select>
                <select
                  className={field}
                  value={agent}
                  onChange={(e) => setAgent(e.target.value)}
                >
                  <option value="">全部智能体</option>
                  {[...new Set(usage.data?.map((r) => r.agent))].map((v) => (
                    <option key={v}>{v}</option>
                  ))}
                </select>
              </div>
              <p>
                按任务主模型和智能体归组，含子任务。用户标识已脱敏。独立探测不计入任务，数据不代表账单。
              </p>
              {usage.isError ? (
                "用量读取失败"
              ) : usage.isLoading ? (
                "正在加载…"
              ) : (
                <strong>
                  {usageRows.reduce((n, r) => n + r.calls, 0)} 次调用 ·{" "}
                  {usageRows.reduce((n, r) => n + r.total, 0).toLocaleString()}{" "}
                  Token
                </strong>
              )}
              {usageRows.map((r) => {
                const m = models.find((x) => x.name === r.name);
                return (
                  <div className={card} key={JSON.stringify(r)}>
                    <strong className="break-all">
                      {m?.model ?? (r.name || "未记录模型")}
                    </strong>
                    <p>
                      {connections.find((x) => x.id === m?.connection_id)
                        ?.label ?? "其他来源"}{" "}
                      · {r.agent} · {r.user}
                    </p>
                    <p>
                      {r.runs} 个任务 · {r.calls} 次调用 · 输入 {r.input} · 输出{" "}
                      {r.output} · 子智能体 {r.sub}
                    </p>
                  </div>
                );
              })}
            </>
          )}
        </fieldset>
      </div>
    </SettingsSection>
  );
}
