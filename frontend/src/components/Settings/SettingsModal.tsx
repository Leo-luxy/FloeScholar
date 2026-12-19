import React, { useEffect, useState } from 'react';
import {
  Check,
  Cpu,
  Database,
  Globe,
  Link2,
  MessageSquareText,
  Plus,
  RefreshCw,
  Search,
  Settings2,
  ShieldCheck,
  Trash2,
  X,
} from 'lucide-react';
import type { AppSettings, PersonaConfig, ProviderConfig, ReaderViewMode, ThemeMode } from '../../types';
import { api, isMacNativeShell, nativeRevealInFinder } from '../../api/client';
import { LiquidSurface } from '../Common/LiquidSurface';

type SettingsTab = 'general' | 'personas' | 'models' | 'providers' | 'network' | 'data' | 'privacy';

interface SettingsModalProps {
  open: boolean;
  initialTab?: SettingsTab;
  onClose: () => void;
  onSettingsChanged: (settings: AppSettings) => void;
}

export const SettingsModal: React.FC<SettingsModalProps> = ({
  open,
  initialTab = 'providers',
  onClose,
  onSettingsChanged,
}) => {
  const [tab, setTab] = useState<SettingsTab>(initialTab);
  const [settings, setSettings] = useState<AppSettings | null>(null);

  // 编辑供应商配置状态（模型列表通过“获取可用模型”+ 勾选选取，无需手填）
  const [editingProvider, setEditingProvider] = useState<ProviderConfig | null>(null);
  const [keyInput, setKeyInput] = useState('');
  const [urlInput, setUrlInput] = useState('');
  const [fetchedModels, setFetchedModels] = useState<string[]>([]);
  const [selectedModels, setSelectedModels] = useState<string[]>([]);
  const [modelFilter, setModelFilter] = useState('');
  const [fetchingModels, setFetchingModels] = useState(false);
  const [testMsg, setTestMsg] = useState('');
  const [testing, setTesting] = useState(false);

  // 添加网关表单（同样支持获取可用模型列表勾选）
  const [gwModal, setGwModal] = useState(false);
  const [gwName, setGwName] = useState('AiHubMix');
  const [gwUrl, setGwUrl] = useState('https://aihubmix.com/v1');
  const [gwKey, setGwKey] = useState('');
  const [gwFetchedModels, setGwFetchedModels] = useState<string[]>(['gpt-4o-mini', 'deepseek-chat', 'claude-3-5-sonnet']);
  const [gwSelectedModels, setGwSelectedModels] = useState<string[]>(['gpt-4o-mini', 'deepseek-chat']);
  const [gwFetching, setGwFetching] = useState(false);
  const [gwFetchMsg, setGwFetchMsg] = useState('');
  const [gwProxy, setGwProxy] = useState(false);

  const [detectingLocal, setDetectingLocal] = useState(false);

  // 全局 AI 规则、自定义讲解风格表单与玻璃透明度本地预览值
  const [globalRulesDraft, setGlobalRulesDraft] = useState('');
  const [rulesSavedTip, setRulesSavedTip] = useState(false);
  const [addingPersona, setAddingPersona] = useState(false);
  const [newPersonaName, setNewPersonaName] = useState('');
  const [newPersonaDesc, setNewPersonaDesc] = useState('');
  const [newPersonaPrompt, setNewPersonaPrompt] = useState('');
  const [localOpacity, setLocalOpacity] = useState<number>(52);

  const previewGlassOpacity = (val: number) => {
    const clamped = Math.max(15, Math.min(95, Math.round(val)));
    setLocalOpacity(clamped);
    const ratio = clamped / 100;
    document.documentElement.style.setProperty('--glass-opacity', ratio.toFixed(2));
    document.documentElement.style.setProperty('--glass-blur-px', `${Math.round(14 + ratio * 18)}px`);
    if (settings) {
      onSettingsChanged({
        ...settings,
        general: { ...settings.general, glass_opacity: clamped },
      });
    }
  };

  const reload = async () => {
    const s = await api.getSettings();
    setSettings(s);
    setGlobalRulesDraft(s.global_ai_rules || '');
    setLocalOpacity(Math.max(15, Math.min(95, s.general.glass_opacity ?? 52)));
    onSettingsChanged(s);
  };

  useEffect(() => {
    if (open) {
      setTab(initialTab);
      void reload();
    }
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        if (editingProvider) {
          setEditingProvider(null);
        } else if (gwModal) {
          setGwModal(false);
        } else {
          onClose();
        }
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, editingProvider, gwModal, onClose]);

  if (!open || !settings) return null;

  const navItems: Array<{ id: SettingsTab; label: string; icon: React.ReactNode }> = [
    { id: 'general', label: '通用', icon: <Settings2 size={14} /> },
    { id: 'personas', label: '讲解风格', icon: <MessageSquareText size={14} /> },
    { id: 'models', label: '模型', icon: <Cpu size={14} /> },
    { id: 'providers', label: '接入', icon: <Link2 size={14} /> },
    { id: 'network', label: '网络', icon: <Globe size={14} /> },
    { id: 'data', label: '数据', icon: <Database size={14} /> },
    { id: 'privacy', label: '隐私政策', icon: <ShieldCheck size={14} /> },
  ];

  const availableSources = [
    ...settings.providers.filter((p) => p.configured),
    ...settings.gateways,
    ...settings.local_models,
  ];
  const configuredCount = settings.providers.filter((p) => p.configured).length;

  const saveGeneral = async (patch: Partial<AppSettings['general']>) => {
    const next = { ...settings.general, ...patch };
    await api.updateSettingsSection('general', next);
    await reload();
  };

  const saveRouting = async (patch: Partial<AppSettings['model_routing']>) => {
    const next = { ...settings.model_routing, ...patch };
    await api.updateSettingsSection('model_routing', next);
    await reload();
  };

  const toggleInList = (list: string[], setList: React.Dispatch<React.SetStateAction<string[]>>, item: string) => {
    setList(list.includes(item) ? list.filter((x) => x !== item) : [...list, item]);
  };

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <LiquidSurface
        material="regular"
        look={{ rim: 0.26, lensing: 0.72, highlight: 0.32 }}
        onClick={(e) => e.stopPropagation()}
        style={{
          width: 840,
          maxWidth: '94vw',
          height: 600,
          maxHeight: '88vh',
          borderRadius: 18,
          boxShadow: 'var(--shadow-modal)',
          display: 'flex',
          overflow: 'hidden',
        }}
      >
        {/* 左侧导航 */}
        <div
          style={{
            width: 175,
            background: 'var(--bg-sidebar)',
            borderRight: '1px solid var(--border-subtle)',
            display: 'flex',
            flexDirection: 'column',
            justifyContent: 'space-between',
            padding: '14px 8px',
          }}
        >
          <div>
            <div style={{ fontSize: 13.5, fontWeight: 600, padding: '0 10px 12px' }}>设置</div>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
              {navItems.map((n) => {
                const active = tab === n.id;
                return (
                  <button
                    key={n.id}
                    type="button"
                    onClick={() => setTab(n.id)}
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      gap: 8,
                      height: 32,
                      padding: '0 10px',
                      borderRadius: 7,
                      border: 'none',
                      background: active ? 'rgba(37, 99, 235, 0.16)' : 'transparent',
                      color: active ? '#60a5fa' : 'var(--text-secondary)',
                      fontSize: 13,
                      cursor: 'pointer',
                      textAlign: 'left',
                    }}
                  >
                    {n.icon}
                    <span>{n.label}</span>
                  </button>
                );
              })}
            </div>
          </div>
          <div style={{ fontSize: 11, color: 'var(--text-muted)', padding: '0 10px' }}>FloeScholar v1.0.0</div>
        </div>

        {/* 右侧内容区 */}
        <div style={{ flex: 1, display: 'flex', flexDirection: 'column', minWidth: 0 }}>
          <div style={{ display: 'flex', justifyContent: 'flex-end', padding: '10px 14px 0' }}>
            <button type="button" className="tb-btn" onClick={onClose}>
              <X size={16} />
            </button>
          </div>

          <div style={{ flex: 1, overflowY: 'auto', padding: '6px 24px 24px' }}>
            {tab === 'general' && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
                <h3 style={h3Style}>通用设置</h3>
                <div style={rowSettingStyle}>
                  <div>
                    <div style={{ fontWeight: 500 }}>界面主题</div>
                    <div style={subDescStyle}>深色适合长时间论文对照阅读，也可切换为浅色。</div>
                  </div>
                  <select
                    value={settings.general.theme}
                    onChange={(e) => void saveGeneral({ theme: e.target.value as ThemeMode })}
                    style={selectStyle}
                  >
                    <option value="dark">深色</option>
                    <option value="light">浅色</option>
                  </select>
                </div>

                <div style={rowSettingStyle}>
                  <div style={{ flex: 1, paddingRight: 16 }}>
                    <div style={{ fontWeight: 500 }}>液态玻璃透明度</div>
                    <div style={subDescStyle}>
                      向左拖动卡片与界面更清透晶莹，向右拖动更偏磨砂稳重（实时生效）。
                    </div>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginTop: 7 }}>
                      {[
                        { label: '极清透 25%', val: 25 },
                        { label: '官方清透 52%', val: 52 },
                        { label: '高磨砂 82%', val: 82 },
                      ].map((preset) => (
                        <button
                          key={preset.val}
                          type="button"
                          onClick={() => {
                            previewGlassOpacity(preset.val);
                            void saveGeneral({ glass_opacity: preset.val });
                          }}
                          style={{
                            ...smallActionBtn,
                            height: 22,
                            padding: '0 8px',
                            fontSize: 11,
                            borderColor: localOpacity === preset.val ? 'var(--accent-blue)' : 'var(--border-subtle)',
                            color: localOpacity === preset.val ? '#60a5fa' : 'var(--text-secondary)',
                          }}
                        >
                          {preset.label}
                        </button>
                      ))}
                    </div>
                  </div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexShrink: 0 }}>
                    <input
                      type="range"
                      data-testid="glass-opacity-slider"
                      className="glass-range-slider"
                      min={15}
                      max={95}
                      step={1}
                      value={localOpacity}
                      onChange={(e) => previewGlassOpacity(Number(e.target.value))}
                      onMouseUp={() => void saveGeneral({ glass_opacity: localOpacity })}
                      onTouchEnd={() => void saveGeneral({ glass_opacity: localOpacity })}
                      onKeyUp={() => void saveGeneral({ glass_opacity: localOpacity })}
                    />
                    <span
                      data-testid="glass-opacity-value"
                      style={{
                        minWidth: 38,
                        textAlign: 'right',
                        fontSize: 12.5,
                        fontWeight: 600,
                        fontVariantNumeric: 'tabular-nums',
                        color: 'var(--accent-teal)',
                      }}
                    >
                      {localOpacity}%
                    </span>
                  </div>
                </div>

                <div style={rowSettingStyle}>
                  <div>
                    <div style={{ fontWeight: 500 }}>默认翻译目标语言</div>
                    <div style={subDescStyle}>支持中/英/日/韩/德/法/西语论文互译。</div>
                  </div>
                  <select
                    value={settings.general.target_lang}
                    onChange={(e) => void saveGeneral({ target_lang: e.target.value })}
                    style={selectStyle}
                  >
                    <option value="zh">简体中文</option>
                    <option value="en">English</option>
                    <option value="ja">日本語</option>
                    <option value="ko">한국어</option>
                    <option value="de">Deutsch</option>
                    <option value="fr">Français</option>
                    <option value="es">Español</option>
                  </select>
                </div>

                <div style={rowSettingStyle}>
                  <div>
                    <div style={{ fontWeight: 500 }}>默认阅读视图</div>
                    <div style={subDescStyle}>打开论文时默认进入原版对照或流式双语。</div>
                  </div>
                  <select
                    value={settings.general.default_reader_mode}
                    onChange={(e) => void saveGeneral({ default_reader_mode: e.target.value as ReaderViewMode })}
                    style={selectStyle}
                  >
                    <option value="split">原版对照（左右分栏）</option>
                    <option value="reflow">流式双语</option>
                    <option value="original">原版 PDF</option>
                    <option value="translated">译文镜像</option>
                  </select>
                </div>

                <div style={rowSettingStyle}>
                  <div>
                    <div style={{ fontWeight: 500 }}>双栏动态同步高亮框</div>
                    <div style={subDescStyle}>开启后，鼠标滑过原文或译文句子时同步框选两侧对应位置（默认关闭）。</div>
                  </div>
                  <input
                    type="checkbox"
                    checked={Boolean(settings.general.enable_dynamic_highlight)}
                    onChange={(e) => void saveGeneral({ enable_dynamic_highlight: e.target.checked })}
                  />
                </div>

                <div style={rowSettingStyle}>
                  <div>
                    <div style={{ fontWeight: 500 }}>arXiv 论文官方 HTML 增强</div>
                    <div style={subDescStyle}>遇到 arXiv 论文时自动拉取官方 HTML 源码提升公式清晰度并离线缓存。</div>
                  </div>
                  <input
                    type="checkbox"
                    checked={settings.general.enable_arxiv_html}
                    onChange={(e) => void saveGeneral({ enable_arxiv_html: e.target.checked })}
                  />
                </div>

                <div style={rowSettingStyle}>
                  <div>
                    <div style={{ fontWeight: 500 }}>OpenAlex 元数据自动补全</div>
                    <div style={subDescStyle}>无 arXiv/DOI 的本地 PDF 导入时发送标题至 OpenAlex 补全作者与年份。</div>
                  </div>
                  <input
                    type="checkbox"
                    checked={settings.general.enable_openalex_enrichment}
                    onChange={(e) => void saveGeneral({ enable_openalex_enrichment: e.target.checked })}
                  />
                </div>
              </div>
            )}

            {tab === 'personas' && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                {/* 最高优先级全局 AI 规则 */}
                <div
                  style={{
                    padding: 13,
                    borderRadius: 10,
                    border: '1px solid rgba(45, 212, 191, 0.35)',
                    background: 'var(--accent-teal-bg)',
                  }}
                >
                  <div style={{ marginBottom: 8 }}>
                    <div style={{ fontWeight: 600, color: 'var(--accent-teal)' }}>全局 AI 规则（最高优先级注入上下文）</div>
                    <div style={{ fontSize: 11.5, color: 'var(--text-secondary)', marginTop: 2 }}>
                      所有论文对话、⌘K 快速提问、自动归类与笔记生成都会最先注入此规则（如“关键术语保留英文并附中文解释”）。
                    </div>
                  </div>
                  <textarea
                    value={globalRulesDraft}
                    onChange={(e) => setGlobalRulesDraft(e.target.value)}
                    rows={3}
                    placeholder="例如：所有公式推导都一步一步展示中间变量维度；对比核心概念时优先用 Markdown 表格；回答结尾无需客套..."
                    style={{
                      width: '100%',
                      padding: 8,
                      borderRadius: 7,
                      background: 'var(--bg-surface)',
                      border: '1px solid var(--border-subtle)',
                      fontSize: 12,
                      lineHeight: 1.5,
                      outline: 'none',
                      resize: 'none',
                    }}
                  />
                  <div style={{ display: 'flex', justifyContent: 'flex-end', marginTop: 8 }}>
                    <button
                      type="button"
                      data-testid="save-global-rules-btn"
                      onClick={async () => {
                        await api.updateSettingsSection('global_ai_rules', globalRulesDraft);
                        setRulesSavedTip(true);
                        await reload();
                        window.setTimeout(() => setRulesSavedTip(false), 1800);
                      }}
                      style={{
                        height: 28,
                        padding: '0 14px',
                        borderRadius: 7,
                        border: 'none',
                        background: 'var(--accent-blue)',
                        color: '#fff',
                        fontSize: 12,
                        fontWeight: 500,
                        cursor: 'pointer',
                      }}
                    >
                      {rulesSavedTip ? '✓ 已保存' : '保存规则'}
                    </button>
                  </div>
                </div>

                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginTop: 4 }}>
                  <div>
                    <h3 style={{ ...h3Style, marginBottom: 2 }}>讲解风格提示词（{settings.personas.length} 种）</h3>
                    <p style={{ ...subDescStyle, margin: 0 }}>可修改提示词或随时新增自定义讲解风格，立即同步到对话栏下拉框。</p>
                  </div>
                  <button
                    type="button"
                    onClick={() => setAddingPersona((v) => !v)}
                    style={{
                      height: 28,
                      padding: '0 11px',
                      borderRadius: 7,
                      border: '1px solid var(--border-strong)',
                      background: 'var(--bg-input)',
                      color: 'var(--text-primary)',
                      fontSize: 12,
                      display: 'inline-flex',
                      alignItems: 'center',
                      gap: 4,
                      cursor: 'pointer',
                    }}
                  >
                    <Plus size={13} />
                    <span>新增讲解风格</span>
                  </button>
                </div>

                {addingPersona && (
                  <div
                    style={{
                      padding: 12,
                      borderRadius: 10,
                      border: '1px solid var(--accent-blue)',
                      background: 'var(--bg-sidebar)',
                      display: 'flex',
                      flexDirection: 'column',
                      gap: 8,
                    }}
                  >
                    <div style={{ display: 'flex', gap: 8 }}>
                      <input
                        value={newPersonaName}
                        onChange={(e) => setNewPersonaName(e.target.value)}
                        placeholder="风格名称（如：审稿人视角 / 代码复现）"
                        style={{
                          flex: 1,
                          height: 30,
                          padding: '0 9px',
                          borderRadius: 6,
                          background: 'var(--bg-input)',
                          border: '1px solid var(--border-subtle)',
                          fontSize: 12,
                        }}
                      />
                      <input
                        value={newPersonaDesc}
                        onChange={(e) => setNewPersonaDesc(e.target.value)}
                        placeholder="一句话描述"
                        style={{
                          flex: 1.2,
                          height: 30,
                          padding: '0 9px',
                          borderRadius: 6,
                          background: 'var(--bg-input)',
                          border: '1px solid var(--border-subtle)',
                          fontSize: 12,
                        }}
                      />
                    </div>
                    <textarea
                      value={newPersonaPrompt}
                      onChange={(e) => setNewPersonaPrompt(e.target.value)}
                      rows={2}
                      placeholder="输入此风格的系统提示词指令..."
                      style={{
                        width: '100%',
                        padding: 8,
                        borderRadius: 6,
                        background: 'var(--bg-input)',
                        border: '1px solid var(--border-subtle)',
                        fontSize: 12,
                        lineHeight: 1.5,
                        resize: 'none',
                        outline: 'none',
                      }}
                    />
                    <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8 }}>
                      <button
                        type="button"
                        onClick={() => setAddingPersona(false)}
                        style={{ height: 26, padding: '0 10px', borderRadius: 6, border: '1px solid var(--border-subtle)', background: 'transparent', cursor: 'pointer', fontSize: 12 }}
                      >
                        取消
                      </button>
                      <button
                        type="button"
                        onClick={async () => {
                          if (!newPersonaName.trim() || !newPersonaPrompt.trim()) return;
                          const created: PersonaConfig = {
                            id: `custom_${Date.now().toString(36)}`,
                            name: newPersonaName.trim(),
                            description: newPersonaDesc.trim() || '自定义讲解风格',
                            system_prompt: newPersonaPrompt.trim(),
                          };
                          const updated = [...settings.personas, created];
                          await api.updateSettingsSection('personas', updated);
                          setNewPersonaName('');
                          setNewPersonaDesc('');
                          setNewPersonaPrompt('');
                          setAddingPersona(false);
                          await reload();
                        }}
                        style={{ height: 26, padding: '0 12px', borderRadius: 6, border: 'none', background: 'var(--accent-blue)', color: '#fff', cursor: 'pointer', fontSize: 12 }}
                      >
                        添加风格
                      </button>
                    </div>
                  </div>
                )}

                {settings.personas.map((per: PersonaConfig) => {
                  const isDefault = ['standard', 'simple', 'detailed', 'seminar'].includes(per.id);
                  return (
                    <div
                      key={per.id}
                      style={{
                        padding: 12,
                        borderRadius: 9,
                        border: '1px solid var(--border-subtle)',
                        background: 'var(--bg-sidebar)',
                      }}
                    >
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 4 }}>
                        <span style={{ fontWeight: 600 }}>{per.name}</span>
                        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                          <span style={{ fontSize: 11.5, color: 'var(--text-muted)' }}>{per.description}</span>
                          {!isDefault && (
                            <button
                              type="button"
                              className="tb-btn"
                              title="删除自定义风格"
                              onClick={async () => {
                                const updated = settings.personas.filter((x) => x.id !== per.id);
                                await api.updateSettingsSection('personas', updated);
                                await reload();
                              }}
                            >
                              <Trash2 size={12} color="#f87171" />
                            </button>
                          )}
                        </div>
                      </div>
                      <textarea
                        defaultValue={per.system_prompt}
                        rows={2}
                        onBlur={async (e) => {
                          const updated = settings.personas.map((x) =>
                            x.id === per.id ? { ...x, system_prompt: e.target.value } : x
                          );
                          await api.updateSettingsSection('personas', updated);
                          await reload();
                        }}
                        style={{
                          width: '100%',
                          marginTop: 6,
                          padding: 8,
                          borderRadius: 6,
                          background: 'var(--bg-input)',
                          border: '1px solid var(--border-subtle)',
                          fontSize: 12,
                          lineHeight: 1.5,
                          resize: 'none',
                          outline: 'none',
                        }}
                      />
                    </div>
                  );
                })}
              </div>
            )}

            {tab === 'models' && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
                <h3 style={h3Style}>任务模型选择与 Token 用量</h3>
                <p style={subDescStyle}>
                  从已接入的云端供应商或本地模型列表中直接点选各任务模型。若未手动指定，系统将自动选用可用渠道或本机模型。
                </p>

                {(['translation', 'qa', 'summary'] as const).map((taskKey) => {
                  const title =
                    taskKey === 'translation' ? '全文翻译模型' : taskKey === 'qa' ? '论文问答模型' : '摘要与笔记模型';
                  const curProv = settings.model_routing[`${taskKey}_provider`];
                  const curModel = settings.model_routing[`${taskKey}_model`];
                  const provObj = availableSources.find((s) => s.id === curProv);
                  return (
                    <div key={taskKey} style={rowSettingStyle}>
                      <span style={{ fontWeight: 500 }}>{title}</span>
                      <div style={{ display: 'flex', gap: 8 }}>
                        <select
                          value={curProv}
                          onChange={(e) => {
                            const nextP = e.target.value;
                            const found = availableSources.find((s) => s.id === nextP);
                            void saveRouting({
                              [`${taskKey}_provider`]: nextP,
                              [`${taskKey}_model`]: found?.models[0] || '',
                            });
                          }}
                          style={selectStyle}
                        >
                          <option value="">自动选择可用模型</option>
                          {availableSources.map((s) => (
                            <option key={s.id} value={s.id}>
                              {s.name}
                            </option>
                          ))}
                        </select>

                        {provObj && provObj.models.length > 0 && (
                          <select
                            value={curModel}
                            onChange={(e) => void saveRouting({ [`${taskKey}_model`]: e.target.value })}
                            style={selectStyle}
                          >
                            {provObj.models.map((m) => (
                              <option key={m} value={m}>
                                {m}
                              </option>
                            ))}
                          </select>
                        )}
                      </div>
                    </div>
                  );
                })}

                <div
                  style={{
                    marginTop: 6,
                    padding: 14,
                    borderRadius: 9,
                    border: '1px solid var(--border-subtle)',
                    background: 'var(--bg-sidebar)',
                  }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 10 }}>
                    <span style={{ fontWeight: 600 }}>Token 用量统计</span>
                    <button
                      type="button"
                      onClick={async () => {
                        await api.clearUsage();
                        await reload();
                      }}
                      style={{ background: 'transparent', border: 'none', color: 'var(--text-muted)', cursor: 'pointer', fontSize: 12 }}
                    >
                      清空统计
                    </button>
                  </div>
                  <div style={{ display: 'flex', gap: 24, fontSize: 13 }}>
                    <div>输入 Tokens：{settings.usage.total_prompt_tokens.toLocaleString()}</div>
                    <div>输出 Tokens：{settings.usage.total_completion_tokens.toLocaleString()}</div>
                    <div style={{ color: 'var(--accent-teal)', fontWeight: 600 }}>
                      总计 Tokens：{settings.usage.total_tokens.toLocaleString()}
                    </div>
                  </div>
                  {settings.usage.breakdown.length > 0 && (
                    <div style={{ marginTop: 10, borderTop: '1px solid var(--border-subtle)', paddingTop: 8, display: 'flex', flexDirection: 'column', gap: 5 }}>
                      {settings.usage.breakdown.slice(0, 6).map((b, i) => (
                        <div key={i} style={{ display: 'flex', justifyContent: 'space-between', fontSize: 11.5, color: 'var(--text-secondary)' }}>
                          <span>
                            {b.model} ({b.task_type})
                          </span>
                          <span>
                            {b.calls} 次 · {(b.pt + b.ct).toLocaleString()} tokens
                          </span>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            )}

            {tab === 'providers' && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
                <div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 4 }}>
                    <span style={{ fontWeight: 600, fontSize: 14 }}>官方供应商</span>
                    <span style={badgeStyle}>
                      {configuredCount} / {settings.providers.length} 可用
                    </span>
                  </div>
                  <div style={subDescStyle}>
                    配置供应商 API Key 后可点击「获取可用模型」拉取并勾选账号内可用模型。密钥仅保存于本机。
                  </div>

                  <div style={{ marginTop: 10, borderRadius: 9, border: '1px solid var(--border-subtle)', overflow: 'hidden' }}>
                    {settings.providers.map((p, idx) => (
                      <div
                        key={p.id}
                        style={{
                          display: 'flex',
                          alignItems: 'center',
                          justifyContent: 'space-between',
                          padding: '11px 14px',
                          borderBottom: idx < settings.providers.length - 1 ? '1px solid var(--border-subtle)' : 'none',
                          background: 'var(--bg-sidebar)',
                        }}
                      >
                        <div>
                          <div style={{ fontWeight: 600, fontSize: 13 }}>{p.name}</div>
                          <div style={{ fontSize: 11.5, color: 'var(--text-muted)', marginTop: 2 }}>
                            <span style={{ color: p.configured ? '#34d399' : 'var(--text-muted)' }}>
                              ● {p.configured ? `已配置 (${p.api_key_masked})` : '未配置'}
                            </span>
                            {' · '}
                            <span>已选 {p.models.length} 个模型</span>
                          </div>
                        </div>

                        <button
                          type="button"
                          onClick={() => {
                            setEditingProvider(p);
                            setKeyInput('');
                            setUrlInput(p.base_url);
                            setFetchedModels(p.models);
                            setSelectedModels(p.models);
                            setModelFilter('');
                            setTestMsg('');
                          }}
                          style={{
                            height: 28,
                            padding: '0 12px',
                            borderRadius: 6,
                            border: p.configured ? '1px solid var(--border-strong)' : 'none',
                            background: p.configured ? 'var(--bg-input)' : 'var(--accent-blue)',
                            color: p.configured ? 'var(--text-primary)' : '#fff',
                            fontSize: 12,
                            cursor: 'pointer',
                          }}
                        >
                          {p.configured ? '设置与选模型' : '配置 API Key'}
                        </button>
                      </div>
                    ))}
                  </div>
                </div>

                {/* 网关 / 中转 */}
                <div>
                  <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 4 }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                      <span style={{ fontWeight: 600, fontSize: 14 }}>网关 / 中转</span>
                      <span style={badgeStyle}>{settings.gateways.length}</span>
                    </div>
                    <button
                      type="button"
                      onClick={() => {
                        setGwFetchMsg('');
                        setGwModal(true);
                      }}
                      style={smallActionBtn}
                    >
                      <Plus size={12} />
                      <span>添加</span>
                    </button>
                  </div>
                  <div style={subDescStyle}>连接提供 OpenAI 兼容接口的网关（如 AiHubMix）、中转或自部署服务，并一键拉取模型列表。</div>

                  {settings.gateways.length > 0 && (
                    <div style={{ marginTop: 8, display: 'flex', flexDirection: 'column', gap: 6 }}>
                      {settings.gateways.map((g) => (
                        <div
                          key={g.id}
                          style={{
                            display: 'flex',
                            justifyContent: 'space-between',
                            alignItems: 'center',
                            padding: '9px 12px',
                            borderRadius: 8,
                            border: '1px solid var(--border-subtle)',
                            background: 'var(--bg-sidebar)',
                          }}
                        >
                          <div>
                            <div style={{ fontWeight: 600 }}>{g.name}</div>
                            <div style={{ fontSize: 11.5, color: 'var(--text-muted)' }}>
                              {g.base_url} · {g.models.length} 个已选模型
                            </div>
                          </div>
                          <div style={{ display: 'flex', gap: 6 }}>
                            <button
                              type="button"
                              style={smallActionBtn}
                              onClick={async () => {
                                const r = await api.testConnection({
                                  provider_id: g.id,
                                  api_type: 'openai',
                                  base_url: g.base_url,
                                  model: g.models[0] || '',
                                  use_proxy: Boolean(g.use_proxy),
                                });
                                alert(r.message);
                              }}
                            >
                              测试连接
                            </button>
                            <button
                              type="button"
                              className="tb-btn"
                              onClick={async () => {
                                await api.deleteGateway(g.id);
                                await reload();
                              }}
                            >
                              <Trash2 size={13} color="#f87171" />
                            </button>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                {/* 本地模型 */}
                <div>
                  <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 4 }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                      <span style={{ fontWeight: 600, fontSize: 14 }}>本地模型</span>
                      <span style={badgeStyle}>{settings.local_models.length} 可用</span>
                    </div>
                    <button
                      type="button"
                      disabled={detectingLocal}
                      onClick={async () => {
                        setDetectingLocal(true);
                        try {
                          await api.detectLocalModels();
                          await reload();
                        } finally {
                          setDetectingLocal(false);
                        }
                      }}
                      style={smallActionBtn}
                    >
                      <Search size={12} />
                      <span>{detectingLocal ? '探测中...' : '探测本地模型'}</span>
                    </button>
                  </div>
                  <div style={subDescStyle}>
                    自动探测本机运行的 Ollama (11434) 或 LM Studio (1234) 并加载可选模型列表。
                  </div>

                  {settings.local_models.length > 0 && (
                    <div style={{ marginTop: 8, display: 'flex', flexDirection: 'column', gap: 6 }}>
                      {settings.local_models.map((lm) => (
                        <div
                          key={lm.id}
                          style={{
                            padding: '9px 12px',
                            borderRadius: 8,
                            border: '1px solid var(--border-subtle)',
                            background: 'var(--bg-sidebar)',
                          }}
                        >
                          <div style={{ fontWeight: 600, color: '#34d399' }}>● {lm.name}</div>
                          <div style={{ fontSize: 11.5, color: 'var(--text-muted)', marginTop: 3 }}>
                            {lm.base_url} · 已探测模型：{lm.models.join(', ')}
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            )}

            {tab === 'network' && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
                <h3 style={h3Style}>网络与代理</h3>
                <label style={{ display: 'flex', flexDirection: 'column', gap: 6, fontSize: 12.5 }}>
                  <span>HTTP / SOCKS5 代理地址（例如 http://127.0.0.1:7890）</span>
                  <input
                    defaultValue={settings.network.http_proxy}
                    onBlur={async (e) => {
                      await api.updateSettingsSection('network', { ...settings.network, http_proxy: e.target.value });
                      await reload();
                    }}
                    style={inputStyle}
                  />
                </label>
                <div style={rowSettingStyle}>
                  <span>遵循系统代理环境变量</span>
                  <input
                    type="checkbox"
                    checked={settings.network.use_system_proxy}
                    onChange={async (e) => {
                      await api.updateSettingsSection('network', {
                        ...settings.network,
                        use_system_proxy: e.target.checked,
                      });
                      await reload();
                    }}
                  />
                </div>
              </div>
            )}

            {tab === 'data' && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
                <h3 style={h3Style}>本地数据存储</h3>
                <p style={subDescStyle}>
                  你的 PDF 原文、文件夹分类、翻译缓存、高亮批注与 Markdown 笔记全部保存在以下本机目录：
                </p>
                <div
                  style={{
                    padding: '10px 12px',
                    borderRadius: 8,
                    background: 'var(--bg-input)',
                    border: '1px solid var(--border-subtle)',
                    fontFamily: 'SF Mono, Menlo, monospace',
                    fontSize: 12,
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                  }}
                >
                  <span>{settings.data_dir}</span>
                  {isMacNativeShell() && (
                    <button type="button" style={smallActionBtn} onClick={() => nativeRevealInFinder(settings.data_dir)}>
                      在访达中打开
                    </button>
                  )}
                </div>
              </div>
            )}

            {tab === 'privacy' && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 12, fontSize: 13, lineHeight: 1.7 }}>
                <h3 style={h3Style}>隐私政策（本地优先）</h3>
                <p style={{ margin: 0, color: 'var(--text-secondary)' }}>
                  • FloeScholar 无需注册任何账号，不含广告、统计埋点或云端遥测。
                </p>
                <p style={{ margin: 0, color: 'var(--text-secondary)' }}>
                  • 所有文献 PDF、文件夹结构、双语译文与 Markdown 笔记均仅保存在你的 Mac 本地磁盘中。
                </p>
                <p style={{ margin: 0, color: 'var(--text-secondary)' }}>
                  • 使用云端 AI 模型时，仅会将当前任务所需的文本段落或框选截图发送至你自行配置的服务商端点；使用本机 Ollama / LM Studio 时数据完全不出本机。
                </p>
              </div>
            )}
          </div>
        </div>
      </LiquidSurface>

      {/* 编辑官方供应商弹窗（获取可用模型列表 + 勾选选取，不手填） */}
      {editingProvider && (
        <div className="modal-backdrop" onClick={() => setEditingProvider(null)}>
          <div
            onClick={(e) => e.stopPropagation()}
            style={{
              width: 490,
              maxWidth: '92vw',
              background: 'var(--bg-elevated)',
              border: '1px solid var(--border-strong)',
              borderRadius: 12,
              boxShadow: 'var(--shadow-modal)',
              padding: 18,
              display: 'flex',
              flexDirection: 'column',
              gap: 12,
            }}
          >
            <div style={{ fontWeight: 600, fontSize: 14 }}>配置 {editingProvider.name}</div>
            <label style={fieldCol}>
              <span>API Key {editingProvider.configured ? '（留空保持原有密钥不变）' : ''}</span>
              <input
                type="password"
                value={keyInput}
                onChange={(e) => setKeyInput(e.target.value)}
                placeholder={editingProvider.configured ? editingProvider.api_key_masked : 'sk-...'}
                style={inputStyle}
              />
            </label>
            <label style={fieldCol}>
              <span>API Base URL</span>
              <input value={urlInput} onChange={(e) => setUrlInput(e.target.value)} style={inputStyle} />
            </label>

            <div>
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 6 }}>
                <span style={{ fontSize: 12, color: 'var(--text-secondary)' }}>
                  勾选启用的模型（已选 {selectedModels.length} 个）
                </span>
                <button
                  type="button"
                  disabled={fetchingModels}
                  style={smallActionBtn}
                  onClick={async () => {
                    setFetchingModels(true);
                    setTestMsg('');
                    try {
                      const res = await api.fetchProviderModels({
                        provider_id: editingProvider.id,
                        api_type: editingProvider.api_type,
                        base_url: urlInput,
                        api_key: keyInput,
                      });
                      setTestMsg(res.message);
                      if (res.ok && res.models.length > 0) {
                        const merged = Array.from(new Set([...selectedModels, ...res.models]));
                        setFetchedModels(merged);
                        if (selectedModels.length === 0) {
                          setSelectedModels(res.models.slice(0, 4));
                        }
                      }
                    } finally {
                      setFetchingModels(false);
                    }
                  }}
                >
                  <RefreshCw size={12} />
                  <span>{fetchingModels ? '拉取中...' : '获取可用模型列表'}</span>
                </button>
              </div>

              <input
                value={modelFilter}
                onChange={(e) => setModelFilter(e.target.value)}
                placeholder="筛选模型..."
                style={{ ...inputStyle, width: '100%', height: 28, marginBottom: 6, fontSize: 12 }}
              />

              <div
                style={{
                  maxHeight: 160,
                  overflowY: 'auto',
                  border: '1px solid var(--border-subtle)',
                  borderRadius: 7,
                  background: 'var(--bg-sidebar)',
                  padding: 6,
                  display: 'flex',
                  flexDirection: 'column',
                  gap: 3,
                }}
              >
                {fetchedModels
                  .filter((m) => !modelFilter.trim() || m.toLowerCase().includes(modelFilter.trim().toLowerCase()))
                  .map((m) => {
                    const checked = selectedModels.includes(m);
                    return (
                      <label
                        key={m}
                        style={{
                          display: 'flex',
                          alignItems: 'center',
                          gap: 8,
                          padding: '4px 7px',
                          borderRadius: 5,
                          cursor: 'pointer',
                          background: checked ? 'rgba(37, 99, 235, 0.14)' : 'transparent',
                          fontSize: 12,
                        }}
                      >
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={() => toggleInList(selectedModels, setSelectedModels, m)}
                        />
                        <span style={{ flex: 1 }}>{m}</span>
                        {checked && <Check size={12} color="var(--accent-teal)" />}
                      </label>
                    );
                  })}
              </div>
            </div>

            {testMsg && <div style={{ fontSize: 12, color: 'var(--accent-teal)' }}>{testMsg}</div>}

            <div style={{ display: 'flex', justifyContent: 'space-between', marginTop: 4 }}>
              <button
                type="button"
                disabled={testing}
                style={smallActionBtn}
                onClick={async () => {
                  setTesting(true);
                  setTestMsg('');
                  try {
                    const r = await api.testConnection({
                      provider_id: editingProvider.id,
                      api_type: editingProvider.api_type,
                      base_url: urlInput,
                      api_key: keyInput,
                      model: selectedModels[0] || fetchedModels[0] || '',
                    });
                    setTestMsg(r.message);
                  } finally {
                    setTesting(false);
                  }
                }}
              >
                {testing ? '测试中...' : '一键测试连接'}
              </button>

              <div style={{ display: 'flex', gap: 8 }}>
                <button type="button" style={smallActionBtn} onClick={() => setEditingProvider(null)}>
                  取消
                </button>
                <button
                  type="button"
                  style={{ ...smallActionBtn, background: 'var(--accent-blue)', border: 'none', color: '#fff' }}
                  onClick={async () => {
                    const patch: Record<string, unknown> = {
                      base_url: urlInput,
                      models: selectedModels.length > 0 ? selectedModels : fetchedModels.slice(0, 3),
                    };
                    if (keyInput.trim()) patch.api_key = keyInput.trim();
                    await api.updateProvider(editingProvider.id, patch);
                    setEditingProvider(null);
                    await reload();
                  }}
                >
                  保存
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* 添加中转/网关弹窗 */}
      {gwModal && (
        <div className="modal-backdrop" onClick={() => setGwModal(false)}>
          <div
            onClick={(e) => e.stopPropagation()}
            style={{
              width: 480,
              maxWidth: '92vw',
              background: 'var(--bg-elevated)',
              border: '1px solid var(--border-strong)',
              borderRadius: 12,
              boxShadow: 'var(--shadow-modal)',
              padding: 18,
              display: 'flex',
              flexDirection: 'column',
              gap: 12,
            }}
          >
            <div style={{ fontWeight: 600, fontSize: 14 }}>添加 OpenAI 兼容网关 / 中转站</div>
            <label style={fieldCol}>
              <span>名称</span>
              <input value={gwName} onChange={(e) => setGwName(e.target.value)} style={inputStyle} />
            </label>
            <label style={fieldCol}>
              <span>Base URL</span>
              <input value={gwUrl} onChange={(e) => setGwUrl(e.target.value)} style={inputStyle} />
            </label>
            <label style={fieldCol}>
              <span>API Key</span>
              <input type="password" value={gwKey} onChange={(e) => setGwKey(e.target.value)} style={inputStyle} />
            </label>

            <div>
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 6 }}>
                <span style={{ fontSize: 12, color: 'var(--text-secondary)' }}>
                  勾选可用模型（已选 {gwSelectedModels.length} 个）
                </span>
                <button
                  type="button"
                  disabled={gwFetching}
                  style={smallActionBtn}
                  onClick={async () => {
                    setGwFetching(true);
                    setGwFetchMsg('');
                    try {
                      const res = await api.fetchProviderModels({
                        api_type: 'openai',
                        base_url: gwUrl,
                        api_key: gwKey,
                        use_proxy: gwProxy,
                      });
                      setGwFetchMsg(res.message);
                      if (res.ok && res.models.length > 0) {
                        setGwFetchedModels(res.models);
                        setGwSelectedModels(res.models.slice(0, 4));
                      }
                    } finally {
                      setGwFetching(false);
                    }
                  }}
                >
                  <RefreshCw size={12} />
                  <span>{gwFetching ? '拉取中...' : '获取可用模型列表'}</span>
                </button>
              </div>

              <div
                style={{
                  maxHeight: 130,
                  overflowY: 'auto',
                  border: '1px solid var(--border-subtle)',
                  borderRadius: 7,
                  background: 'var(--bg-sidebar)',
                  padding: 6,
                  display: 'flex',
                  flexDirection: 'column',
                  gap: 3,
                }}
              >
                {gwFetchedModels.map((m) => {
                  const checked = gwSelectedModels.includes(m);
                  return (
                    <label
                      key={m}
                      style={{
                        display: 'flex',
                        alignItems: 'center',
                        gap: 8,
                        padding: '4px 7px',
                        borderRadius: 5,
                        cursor: 'pointer',
                        fontSize: 12,
                      }}
                    >
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={() => toggleInList(gwSelectedModels, setGwSelectedModels, m)}
                      />
                      <span>{m}</span>
                    </label>
                  );
                })}
              </div>
              {gwFetchMsg && <div style={{ fontSize: 11.5, color: 'var(--accent-teal)', marginTop: 4 }}>{gwFetchMsg}</div>}
            </div>

            <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 12.5 }}>
              <input type="checkbox" checked={gwProxy} onChange={(e) => setGwProxy(e.target.checked)} />
              <span>通过网络设置中的代理访问此网关</span>
            </label>
            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8 }}>
              <button type="button" style={smallActionBtn} onClick={() => setGwModal(false)}>
                取消
              </button>
              <button
                type="button"
                style={{ ...smallActionBtn, background: 'var(--accent-blue)', border: 'none', color: '#fff' }}
                onClick={async () => {
                  await api.saveGateway({
                    name: gwName,
                    base_url: gwUrl,
                    api_key: gwKey,
                    models: gwSelectedModels.length > 0 ? gwSelectedModels : gwFetchedModels.slice(0, 2),
                    use_proxy: gwProxy,
                  });
                  setGwModal(false);
                  await reload();
                }}
              >
                保存网关
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

const h3Style: React.CSSProperties = { margin: '0 0 4px', fontSize: 15, fontWeight: 600 };
const subDescStyle: React.CSSProperties = { fontSize: 12, color: 'var(--text-muted)', lineHeight: 1.5 };
const rowSettingStyle: React.CSSProperties = {
  display: 'flex',
  alignItems: 'center',
  justifyContent: 'space-between',
  gap: 16,
  padding: '10px 12px',
  borderRadius: 9,
  background: 'var(--bg-sidebar)',
  border: '1px solid var(--border-subtle)',
};
const selectStyle: React.CSSProperties = {
  height: 30,
  padding: '0 10px',
  borderRadius: 6,
  background: 'var(--bg-input)',
  border: '1px solid var(--border-subtle)',
  fontSize: 12.5,
  outline: 'none',
};
const badgeStyle: React.CSSProperties = {
  fontSize: 11,
  padding: '1px 7px',
  borderRadius: 10,
  background: 'var(--bg-input)',
  color: 'var(--text-secondary)',
};
const smallActionBtn: React.CSSProperties = {
  height: 28,
  padding: '0 11px',
  borderRadius: 6,
  border: '1px solid var(--border-strong)',
  background: 'var(--bg-input)',
  display: 'inline-flex',
  alignItems: 'center',
  gap: 5,
  fontSize: 12,
  cursor: 'pointer',
};
const fieldCol: React.CSSProperties = {
  display: 'flex',
  flexDirection: 'column',
  gap: 5,
  fontSize: 12,
  color: 'var(--text-secondary)',
};
const inputStyle: React.CSSProperties = {
  height: 32,
  padding: '0 10px',
  borderRadius: 7,
  background: 'var(--bg-input)',
  border: '1px solid var(--border-subtle)',
  fontSize: 13,
  outline: 'none',
};
