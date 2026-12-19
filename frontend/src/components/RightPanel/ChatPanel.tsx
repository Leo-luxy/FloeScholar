import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowUp,
  BookmarkPlus,
  BookOpen,
  ChevronDown,
  ChevronRight,
  ChevronsUpDown,
  FileText,
  MessageSquare,
  Paperclip,
  Plus,
  Trash2,
  X,
} from 'lucide-react';
import type { AiContextItem, ChatAttachmentItem, ChatMessage, ChatSession, PersonaConfig } from '../../types';
import { api } from '../../api/client';
import { RichMarkdown } from '../Common/RichMarkdown';

interface ChatPanelProps {
  paperId: string;
  personas: PersonaConfig[];
  availableModelOptions: Array<{ providerId: string; providerName: string; model: string }>;
  defaultQaModel: string;
  contextItems: AiContextItem[];
  autoAskNonce: number;
  onRemoveContextItem: (id: string) => void;
  onClearContextItems: () => void;
  onJumpCitation: (page: number, blockId: string) => void;
  onOpenImage?: (url: string, caption?: string) => void;
  onNoteUpdated?: () => void;
  onSwitchToNotes?: () => void;
}

export const ChatPanel: React.FC<ChatPanelProps> = ({
  paperId,
  personas,
  availableModelOptions,
  defaultQaModel,
  contextItems,
  autoAskNonce,
  onRemoveContextItem,
  onClearContextItems,
  onJumpCitation,
  onOpenImage,
  onNoteUpdated,
  onSwitchToNotes,
}) => {
  const [sessions, setSessions] = useState<ChatSession[]>([]);
  const [activeSessionId, setActiveSessionId] = useState<string | null>(null);
  const [question, setQuestion] = useState('');
  const [persona, setPersona] = useState(() => personas[0]?.id || 'standard');
  const [selectedModelVal, setSelectedModelVal] = useState('');
  const [attachments, setAttachments] = useState<ChatAttachmentItem[]>([]);
  const [uploadingAtt, setUploadingAtt] = useState(false);

  const [streaming, setStreaming] = useState(false);
  const [streamContent, setStreamContent] = useState('');
  const [streamReasoning, setStreamReasoning] = useState('');
  const [expandedReasoning, setExpandedReasoning] = useState<Record<string, boolean>>({});
  const [expandedCommentKey, setExpandedCommentKey] = useState<Record<string, boolean>>({});
  const [savedMsgNoteId, setSavedMsgNoteId] = useState<string | null>(null);
  const [noteBannerMsgId, setNoteBannerMsgId] = useState<string | null>(null);

  const [contextUsage, setContextUsage] = useState<{
    model: string;
    context_limit: number;
    used_tokens: number;
    used_pct?: number;
    remaining_tokens: number;
    remaining_pct: number;
  } | null>(null);

  const scrollRef = useRef<HTMLDivElement | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const loadSessions = async () => {
    const res = await api.listChatSessions(paperId);
    setSessions(res.sessions);
    if (res.sessions.length > 0 && (!activeSessionId || !res.sessions.some((s) => s.id === activeSessionId))) {
      setActiveSessionId(res.sessions[0].id);
    } else if (res.sessions.length === 0) {
      setActiveSessionId(null);
    }
  };

  useEffect(() => {
    void loadSessions();
  }, [paperId]);

  useEffect(() => {
    if (personas.length > 0 && !personas.some((p) => p.id === persona)) {
      setPersona(personas[0].id);
    }
  }, [personas, persona]);

  const activeSession = useMemo(
    () => sessions.find((s) => s.id === activeSessionId) || null,
    [sessions, activeSessionId]
  );

  const refreshContextUsage = () => {
    const [prov, mod] = selectedModelVal ? selectedModelVal.split('::') : ['', ''];
    void api
      .getChatContextUsage(paperId, {
        session_id: activeSessionId,
        provider: prov || undefined,
        model: mod || undefined,
      })
      .then((u) => setContextUsage(u))
      .catch(() => {});
  };

  useEffect(() => {
    refreshContextUsage();
  }, [paperId, activeSessionId, selectedModelVal, sessions.length]);

  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [activeSession?.messages.length, streamContent, streamReasoning]);

  const handleUploadFiles = async (fileList: FileList | File[]) => {
    const arr = Array.from(fileList);
    if (arr.length === 0) return;
    setUploadingAtt(true);
    try {
      for (const f of arr) {
        const extracted = await api.extractChatAttachment(f);
        setAttachments((prev) => [...prev, extracted]);
      }
    } catch (e) {
      alert(`附件解析失败：${e instanceof Error ? e.message : '未知错误'}`);
    } finally {
      setUploadingAtt(false);
    }
  };

  const handlePaste = (e: React.ClipboardEvent<HTMLTextAreaElement>) => {
    const items = Array.from(e.clipboardData?.items || []);
    const imgFiles: File[] = [];
    for (const it of items) {
      if (it.kind === 'file' && it.type.startsWith('image/')) {
        const f = it.getAsFile();
        if (f) imgFiles.push(f);
      }
    }
    if (imgFiles.length > 0) {
      e.preventDefault();
      void handleUploadFiles(imgFiles);
    }
  };

  const sendQuestion = async (overrideQ?: string) => {
    const rawQ = (overrideQ ?? question).trim();
    const commentedCtx = contextItems
      .filter((c) => (c.comment || '').trim())
      .map((c) => c.comment!.trim())
      .join('；');
    const q =
      rawQ ||
      (commentedCtx
        ? commentedCtx
        : contextItems.length > 0 || attachments.length > 0
        ? '请结合我添加的上下文批注与附件详细讲解这部分内容。'
        : '');
    if (!q || streaming) return;
    if (!overrideQ) setQuestion('');

    const snapshotItems = [...contextItems];
    const snapshotAtts = [...attachments];
    onClearContextItems();
    setAttachments([]);

    const firstImg =
      snapshotItems.find((x) => x.imageDataUrl)?.imageDataUrl ||
      snapshotAtts.find((a) => a.kind === 'image' && a.image_data_url)?.image_data_url ||
      '';
    const firstItem = snapshotItems[0];

    const tempUserMsg: ChatMessage = {
      id: `tmp_u_${Date.now()}`,
      role: 'user',
      content: q,
      citations: [],
      reasoning_text: '',
      persona,
      model_used: '',
      image_data_url: firstImg,
      context_items: snapshotItems.map((it) => ({
        page_num: it.pageNum,
        block_id: it.blockId || '',
        text: it.text || '',
        comment: it.comment || '',
        image_data_url: it.imageDataUrl || '',
      })),
      attachments: snapshotAtts,
      prompt_tokens: 0,
      completion_tokens: 0,
      created_at: new Date().toISOString(),
    };

    if (activeSession) {
      setSessions((prev) =>
        prev.map((s) => (s.id === activeSession.id ? { ...s, messages: [...s.messages, tempUserMsg] } : s))
      );
    } else {
      const tempSess: ChatSession = {
        id: 'pending',
        paper_id: paperId,
        title: q.slice(0, 24),
        created_at: new Date().toISOString(),
        updated_at: new Date().toISOString(),
        messages: [tempUserMsg],
      };
      setSessions([tempSess]);
      setActiveSessionId('pending');
    }

    setStreaming(true);
    setStreamContent('');
    setStreamReasoning('');
    let realSessionId = activeSession && activeSession.id !== 'pending' ? activeSession.id : null;
    const [pickedProv, pickedModel] = selectedModelVal ? selectedModelVal.split('::') : ['', ''];

    try {
      await api.streamChat(
        paperId,
        {
          session_id: realSessionId,
          question: q,
          persona,
          selected_text: firstItem?.text || '',
          selected_block_id: firstItem?.blockId || '',
          selected_page: firstItem?.pageNum,
          image_data_url: firstImg,
          context_items: tempUserMsg.context_items,
          attachments: snapshotAtts,
          provider_override: pickedProv || undefined,
          model_override: pickedModel || undefined,
        },
        (ev) => {
          if (ev.type === 'meta' && typeof ev.session_id === 'string') {
            realSessionId = ev.session_id;
          } else if (ev.type === 'reasoning' && typeof ev.text === 'string') {
            setStreamReasoning((prev) => prev + ev.text);
          } else if (ev.type === 'delta' && typeof ev.text === 'string') {
            setStreamContent((prev) => prev + ev.text);
          } else if (ev.type === 'done') {
            if (ev.note_updated) {
              onNoteUpdated?.();
              if (typeof ev.message_id === 'string') {
                setNoteBannerMsgId(ev.message_id);
              }
            }
            const ctxLimitEv = Number(ev.context_limit ?? ev.context_limit_tokens ?? 0);
            const ctxUsedEv = Number(ev.context_used_tokens ?? 0);
            if (ctxLimitEv > 0 && typeof ev.context_used_tokens === 'number') {
              const rem = Math.max(0, ctxLimitEv - ctxUsedEv);
              setContextUsage({
                model: String(ev.model || ''),
                context_limit: ctxLimitEv,
                used_tokens: ctxUsedEv,
                used_pct: Math.round((ctxUsedEv / Math.max(1, ctxLimitEv)) * 1000) / 10,
                remaining_tokens: rem,
                remaining_pct: Math.round((rem / Math.max(1, ctxLimitEv)) * 1000) / 10,
              });
            }
          } else if (ev.type === 'error' && typeof ev.message === 'string') {
            setStreamContent((prev) => prev + `\n\n> 错误：${ev.message}`);
          }
        }
      );
      if (realSessionId) setActiveSessionId(realSessionId);
      await loadSessions();
    } catch (err) {
      setStreamContent(`请求失败：${err instanceof Error ? err.message : '未知错误'}`);
    } finally {
      setStreaming(false);
      setStreamContent('');
      setStreamReasoning('');
    }
  };

  useEffect(() => {
    if (autoAskNonce > 0 && contextItems.length > 0 && !streaming) {
      void sendQuestion();
    }
  }, [autoAskNonce]);

  const handleSaveReplyToNotes = async (msg: ChatMessage) => {
    const title = `AI 对话精华 · ${new Date(msg.created_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}`;
    await api.appendPaperNote(paperId, title, msg.content);
    setSavedMsgNoteId(msg.id);
    onNoteUpdated?.();
    window.setTimeout(() => setSavedMsgNoteId(null), 2000);
  };

  const quickPrompts = ['这篇论文的核心创新是什么？', '解释方法', '把刚才的关键结论写入笔记'];

  // 上下文占用小圆环参数：未开始对话且无待发送内容时显示 0% 空底轨，随真实对话与输入占用顺时针递增
  const ctxLimit = contextUsage?.context_limit || 128_000;
  const hasMessages = Boolean(activeSession && activeSession.messages.length > 0);
  const pendingChars = useMemo(() => {
    let chars = question.trim().length;
    for (const ci of contextItems) {
      chars += (ci.text?.length || 0) + (ci.comment?.length || 0) + (ci.imageDataUrl ? 1200 : 0);
    }
    for (const att of attachments) {
      chars += (att.text_content?.length || 0) + (att.kind === 'image' ? 1200 : 0);
    }
    return chars;
  }, [question, contextItems, attachments]);
  const pendingTokens = pendingChars > 0 ? Math.max(1, Math.round(pendingChars / 3)) : 0;
  const baseUsedTokens = hasMessages ? (contextUsage?.used_tokens ?? 0) : 0;
  const usedTokens = Math.min(ctxLimit, baseUsedTokens + pendingTokens);
  const usedPct = ctxLimit > 0 ? Math.min(100, (usedTokens / ctxLimit) * 100) : 0;
  const arcPct = usedTokens === 0 ? 0 : Math.max(2.5, usedPct);
  const usedPctLabel = usedTokens === 0 ? '0%' : usedPct < 1 ? '<1%' : `${Math.round(usedPct)}%`;
  const ringColor = usedPct < 60 ? '#2dd4bf' : usedPct < 85 ? '#f59e0b' : '#f43f5e';
  const radius = 8;
  const circ = 2 * Math.PI * radius;
  const dashOffset = circ * (1 - arcPct / 100);
  const ctxLimitLabel =
    ctxLimit >= 1_000_000
      ? '1M'
      : ctxLimit >= 1000
      ? ctxLimit % 1024 === 0
        ? `${ctxLimit / 1024}K`
        : `${Math.round(ctxLimit / 1000)}K`
      : String(ctxLimit);

  const activePersonaName = personas.find((p) => p.id === persona)?.name || '标准风格';
  const pickedOption = availableModelOptions.find((opt) => `${opt.providerId}::${opt.model}` === selectedModelVal);
  const selectedModelLabel = !selectedModelVal
    ? defaultQaModel
      ? `默认 (${defaultQaModel})`
      : '自动选择模型'
    : pickedOption
    ? pickedOption.model
    : selectedModelVal.split('::')[1] || selectedModelVal;
  const selectedModelTitle = !selectedModelVal
    ? selectedModelLabel
    : pickedOption
    ? `${pickedOption.model} · ${pickedOption.providerName}`
    : selectedModelLabel;
  const activeModelName = contextUsage?.model || pickedOption?.model || defaultQaModel || '当前模型';

  return (
    <div style={{ flex: 1, display: 'flex', flexDirection: 'column', minHeight: 0 }}>
      {/* 会话选择条 */}
      <div
        style={{
          height: 36,
          padding: '0 10px',
          borderBottom: '1px solid var(--border-subtle)',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 6,
        }}
      >
        <select
          value={activeSessionId || ''}
          onChange={(e) => setActiveSessionId(e.target.value || null)}
          style={{
            flex: 1,
            minWidth: 0,
            background: 'transparent',
            border: 'none',
            fontSize: 12.5,
            outline: 'none',
            cursor: 'pointer',
          }}
        >
          {sessions.length === 0 && <option value="">新对话</option>}
          {sessions.map((s) => (
            <option key={s.id} value={s.id}>
              {s.title}
            </option>
          ))}
        </select>

        <button
          type="button"
          className="tb-btn"
          title="新建对话"
          onClick={async () => {
            const res = await api.createChatSession(paperId, '新对话');
            setSessions((prev) => [res.session, ...prev]);
            setActiveSessionId(res.session.id);
          }}
        >
          <Plus size={14} />
        </button>

        {activeSession && activeSession.id !== 'pending' && (
          <button
            type="button"
            className="tb-btn"
            title="删除当前对话（生涯历史提问总次数保留）"
            onClick={async () => {
              await api.deleteChatSession(activeSession.id);
              await loadSessions();
            }}
          >
            <Trash2 size={13} />
          </button>
        )}
      </div>

      {/* 对话消息流 */}
      <div ref={scrollRef} style={{ flex: 1, overflowY: 'auto', padding: '12px 12px 16px' }}>
        {(!activeSession || activeSession.messages.length === 0) && !streaming && (
          <div style={{ padding: '18px 6px', color: 'var(--text-muted)', fontSize: 12.5, lineHeight: 1.6 }}>
            <div style={{ color: 'var(--text-secondary)', fontWeight: 500, marginBottom: 8 }}>
              带着问题读论文 · 读写笔记 · 多模态附件
            </div>
            <div>
              支持划词 / 框选批注加入上下文、上传或粘贴图片与文档附件、切换自定义讲解风格与全局 AI 规则，也可直接指挥 AI 将重点写入或读取本地笔记。
            </div>
          </div>
        )}

        {activeSession?.messages.map((msg) => {
          if (msg.role === 'user') {
            const msgComments = msg.context_items || [];
            const msgAtts = msg.attachments || [];
            return (
              <div key={msg.id} style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-end', marginBottom: 14, gap: 5 }}>
                {/* 气泡正上方：Comment N 与附件折叠胶囊 */}
                {(msgComments.length > 0 || msgAtts.length > 0) && (
                  <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'flex-end', gap: 5, maxWidth: '92%' }}>
                    {msgComments.map((ci, cIdx) => {
                      const cKey = `${msg.id}_c_${cIdx}`;
                      const isExp = Boolean(expandedCommentKey[cKey]);
                      return (
                        <button
                          key={cKey}
                          type="button"
                          onClick={() => setExpandedCommentKey((p) => ({ ...p, [cKey]: !isExp }))}
                          className="liquid-pill"
                          style={{
                            display: 'inline-flex',
                            alignItems: 'center',
                            gap: 4,
                            padding: '2px 8px',
                            borderRadius: 999,
                            fontSize: 11,
                            color: 'var(--accent-teal)',
                            borderColor: 'rgba(45, 212, 191, 0.36)',
                            background: 'var(--accent-teal-bg)',
                            cursor: 'pointer',
                          }}
                        >
                          <MessageSquare size={10} />
                          <span>Comment {cIdx + 1}</span>
                          {ci.page_num ? <span style={{ opacity: 0.75 }}>· p.{ci.page_num}</span> : null}
                          {isExp ? <ChevronDown size={10} /> : <ChevronRight size={10} />}
                        </button>
                      );
                    })}
                    {msgAtts.map((att, aIdx) => (
                      <span
                        key={`${msg.id}_a_${aIdx}`}
                        className="liquid-pill"
                        style={{
                          display: 'inline-flex',
                          alignItems: 'center',
                          gap: 4,
                          padding: '2px 8px',
                          borderRadius: 999,
                          fontSize: 11,
                          color: '#60a5fa',
                        }}
                      >
                        {att.kind === 'image' ? <Paperclip size={10} /> : <FileText size={10} />}
                        <span style={{ maxWidth: 110, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                          {att.name}
                        </span>
                      </span>
                    ))}
                  </div>
                )}

                {/* 点击 Comment N 展开的批注上下文详情卡 */}
                {msgComments.map((ci, cIdx) => {
                  const cKey = `${msg.id}_c_${cIdx}`;
                  if (!expandedCommentKey[cKey]) return null;
                  return (
                    <div
                      key={`${cKey}_detail`}
                      className="liquid-glass"
                      style={{
                        maxWidth: '92%',
                        width: 280,
                        borderRadius: 10,
                        padding: '8px 10px',
                        fontSize: 11.5,
                        lineHeight: 1.5,
                        textAlign: 'left',
                      }}
                    >
                      <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 4, color: 'var(--accent-teal)', fontWeight: 600 }}>
                        <span>Comment {cIdx + 1}</span>
                        {ci.page_num ? (
                          <button
                            type="button"
                            onClick={() => onJumpCitation(ci.page_num!, ci.block_id || '')}
                            style={{ border: 'none', background: 'transparent', color: '#60a5fa', fontSize: 11, cursor: 'pointer', padding: 0 }}
                          >
                            跳至第 {ci.page_num} 页
                          </button>
                        ) : null}
                      </div>
                      {ci.image_data_url && (
                        <img
                          src={ci.image_data_url}
                          alt=""
                          onClick={() => onOpenImage?.(ci.image_data_url!)}
                          style={{ maxWidth: '100%', maxHeight: 110, borderRadius: 6, marginBottom: 5, cursor: 'zoom-in', background: '#fff' }}
                        />
                      )}
                      {ci.comment && (
                        <div style={{ color: 'var(--text-primary)', marginBottom: 4 }}>
                          <strong>我的批注：</strong>
                          {ci.comment}
                        </div>
                      )}
                      {ci.text && (
                        <div style={{ color: 'var(--text-muted)', fontSize: 11, borderLeft: '2px solid var(--border-strong)', paddingLeft: 6 }}>
                          {ci.text}
                        </div>
                      )}
                    </div>
                  );
                })}

                {msg.image_data_url && msgComments.every((ci) => !ci.image_data_url) && (
                  <img
                    src={msg.image_data_url}
                    alt="附带图片"
                    onClick={() => onOpenImage?.(msg.image_data_url)}
                    style={{ maxWidth: '78%', borderRadius: 7, border: '1px solid var(--border-strong)', cursor: 'zoom-in' }}
                  />
                )}

                <div
                  style={{
                    maxWidth: '88%',
                    padding: '8px 12px',
                    borderRadius: 11,
                    background: 'rgba(37, 99, 235, 0.24)',
                    border: '1px solid rgba(59, 130, 246, 0.35)',
                    fontSize: 13,
                    lineHeight: 1.5,
                  }}
                >
                  {msg.content}
                </div>
              </div>
            );
          }

          const isExp = expandedReasoning[msg.id] ?? false;
          return (
            <div key={msg.id} style={{ marginBottom: 16 }}>
              {msg.reasoning_text && (
                <button
                  type="button"
                  onClick={() => setExpandedReasoning((p) => ({ ...p, [msg.id]: !isExp }))}
                  style={{
                    display: 'inline-flex',
                    alignItems: 'center',
                    gap: 4,
                    background: 'transparent',
                    border: 'none',
                    color: 'var(--text-muted)',
                    fontSize: 11.5,
                    cursor: 'pointer',
                    padding: '2px 0 6px',
                  }}
                >
                  {isExp ? <ChevronDown size={12} /> : <ChevronRight size={12} />}
                  <span>思考过程 · 约 {Math.max(20, Math.round(msg.reasoning_text.length / 3))} tokens</span>
                </button>
              )}
              {isExp && msg.reasoning_text && (
                <div
                  style={{
                    padding: '8px 10px',
                    marginBottom: 8,
                    borderRadius: 7,
                    background: 'var(--bg-input)',
                    fontSize: 11.5,
                    color: 'var(--text-secondary)',
                    whiteSpace: 'pre-wrap',
                  }}
                >
                  {msg.reasoning_text}
                </div>
              )}

              <RichMarkdown
                content={msg.content}
                onJumpCitation={onJumpCitation}
                onOpenImage={onOpenImage}
              />

              <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginTop: 6 }}>
                <button
                  type="button"
                  onClick={() => void handleSaveReplyToNotes(msg)}
                  style={{
                    border: 'none',
                    background: 'transparent',
                    color: savedMsgNoteId === msg.id ? 'var(--accent-teal)' : 'var(--text-muted)',
                    fontSize: 11,
                    display: 'inline-flex',
                    alignItems: 'center',
                    gap: 4,
                    cursor: 'pointer',
                    padding: 0,
                  }}
                  title="将此条回答追加记录到论文 Markdown 笔记"
                >
                  <BookmarkPlus size={11} />
                  <span>{savedMsgNoteId === msg.id ? '已写入笔记' : '写入笔记'}</span>
                </button>

                {(noteBannerMsgId === msg.id || msg.content.includes('已自动写入阅读笔记')) && onSwitchToNotes && (
                  <button
                    type="button"
                    onClick={onSwitchToNotes}
                    style={{
                      border: 'none',
                      background: 'transparent',
                      color: '#60a5fa',
                      fontSize: 11,
                      display: 'inline-flex',
                      alignItems: 'center',
                      gap: 3,
                      cursor: 'pointer',
                      padding: 0,
                    }}
                  >
                    <BookOpen size={11} />
                    <span>查看渲染笔记</span>
                  </button>
                )}
              </div>
            </div>
          );
        })}

        {streaming && (
          <div style={{ marginBottom: 16 }}>
            {streamReasoning && (
              <div style={{ fontSize: 11.5, color: 'var(--text-muted)', marginBottom: 6 }}>
                • 思考中... ({streamReasoning.length} 字符)
              </div>
            )}
            {streamContent ? (
              <RichMarkdown content={streamContent} onJumpCitation={onJumpCitation} onOpenImage={onOpenImage} />
            ) : (
              <div style={{ fontSize: 12.5, color: 'var(--text-muted)' }}>正在结合论文、笔记与上下文组织回答...</div>
            )}
          </div>
        )}
      </div>

      {/* 底部输入区 */}
      <div style={{ padding: '8px 12px 12px', borderTop: '1px solid var(--border-subtle)' }}>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginBottom: 8 }}>
          {quickPrompts.map((qp) => (
            <button
              key={qp}
              type="button"
              onClick={() => void sendQuestion(qp)}
              style={{
                padding: '3px 9px',
                borderRadius: 6,
                border: '1px solid var(--border-subtle)',
                background: 'var(--bg-input)',
                color: 'var(--text-secondary)',
                fontSize: 11.5,
                cursor: 'pointer',
              }}
            >
              {qp}
            </button>
          ))}
        </div>

        {/* 上下文批注胶囊与已上传图片/文件附件 */}
        {(contextItems.length > 0 || attachments.length > 0) && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 5, marginBottom: 8, maxHeight: 155, overflowY: 'auto' }}>
            {contextItems.length > 0 && (
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', fontSize: 11, color: 'var(--text-muted)' }}>
                <span>已附带 {contextItems.length} 项上下文批注</span>
                <button
                  type="button"
                  onClick={onClearContextItems}
                  style={{ border: 'none', background: 'transparent', color: 'var(--text-muted)', cursor: 'pointer', fontSize: 11 }}
                >
                  清空
                </button>
              </div>
            )}
            {contextItems.map((it, idx) => (
              <div
                key={it.id}
                className="liquid-pill"
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  gap: 8,
                  padding: '5px 8px',
                  borderRadius: 8,
                  background: 'var(--accent-teal-bg)',
                  borderColor: 'rgba(45, 212, 191, 0.34)',
                  fontSize: 11.5,
                }}
              >
                <div
                  onClick={() => {
                    if (it.pageNum) onJumpCitation(it.pageNum, it.blockId || '');
                  }}
                  style={{ display: 'flex', alignItems: 'center', gap: 7, minWidth: 0, cursor: it.pageNum ? 'pointer' : 'default' }}
                >
                  {it.imageDataUrl && (
                    <img src={it.imageDataUrl} alt="" style={{ height: 26, borderRadius: 4, background: '#fff', flexShrink: 0 }} />
                  )}
                  <div style={{ minWidth: 0 }}>
                    <div style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', color: 'var(--text-primary)' }}>
                      Comment {idx + 1} · {it.pageNum ? `P.${it.pageNum} · ` : ''}
                      {it.comment ? `批注：${it.comment}` : it.text || '视觉框选截图'}
                    </div>
                  </div>
                </div>
                <X size={13} style={{ cursor: 'pointer', flexShrink: 0 }} onClick={() => onRemoveContextItem(it.id)} />
              </div>
            ))}

            {attachments.map((att, aIdx) => (
              <div
                key={`pending_att_${aIdx}`}
                className="liquid-pill"
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  gap: 8,
                  padding: '4px 8px',
                  borderRadius: 8,
                  fontSize: 11.5,
                }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: 7, minWidth: 0 }}>
                  {att.kind === 'image' && att.image_data_url ? (
                    <img src={att.image_data_url} alt={att.name} style={{ height: 26, borderRadius: 4, flexShrink: 0 }} />
                  ) : (
                    <FileText size={14} color="#60a5fa" style={{ flexShrink: 0 }} />
                  )}
                  <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                    {att.name}
                  </span>
                </div>
                <X
                  size={13}
                  style={{ cursor: 'pointer', flexShrink: 0 }}
                  onClick={() => setAttachments((prev) => prev.filter((_, i) => i !== aIdx))}
                />
              </div>
            ))}
          </div>
        )}

        <input
          ref={fileInputRef}
          type="file"
          multiple
          accept="image/*,.pdf,.md,.txt,.csv,.json,.tex,.py"
          style={{ display: 'none' }}
          onChange={(e) => {
            if (e.target.files) {
              void handleUploadFiles(e.target.files);
              e.target.value = '';
            }
          }}
        />

        <div
          style={{
            borderRadius: 11,
            border: '1px solid var(--border-strong)',
            background: 'var(--bg-input)',
            padding: '8px 10px',
          }}
        >
          <textarea
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            onPaste={handlePaste}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault();
                void sendQuestion();
              }
            }}
            rows={2}
            placeholder="就这篇论文提问、贴图或指挥 AI 写入笔记..."
            style={{
              width: '100%',
              background: 'transparent',
              border: 'none',
              outline: 'none',
              resize: 'none',
              fontSize: 13,
              lineHeight: 1.45,
            }}
          />

          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginTop: 6, gap: 6 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 6, minWidth: 0, flex: 1 }}>
              <button
                type="button"
                className="tb-btn"
                disabled={uploadingAtt}
                onClick={() => fileInputRef.current?.click()}
                title="插入图片或文档附件（PDF / Markdown / TXT / CSV / 代码）"
                style={{ padding: '0 4px', flexShrink: 0 }}
              >
                <Paperclip size={13} color={uploadingAtt ? 'var(--accent-teal)' : undefined} />
              </button>

              <div
                title="选择讲解风格"
                style={{
                  position: 'relative',
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: 2,
                  flexShrink: 0,
                  padding: '2px 4px',
                  borderRadius: 6,
                  fontSize: 11.5,
                  color: 'var(--text-secondary)',
                }}
              >
                <span style={{ whiteSpace: 'nowrap' }}>{activePersonaName}</span>
                <ChevronsUpDown size={11} style={{ flexShrink: 0, opacity: 0.65 }} />
                <select
                  aria-label="选择讲解风格"
                  value={persona}
                  onChange={(e) => setPersona(e.target.value)}
                  style={{
                    position: 'absolute',
                    inset: 0,
                    width: '100%',
                    height: '100%',
                    opacity: 0,
                    cursor: 'pointer',
                  }}
                >
                  {personas.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                    </option>
                  ))}
                </select>
              </div>

              <div
                title={selectedModelTitle}
                data-testid="chat-model-selector"
                style={{
                  position: 'relative',
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: 3,
                  minWidth: 0,
                  flex: '0 1 auto',
                  maxWidth: '100%',
                  padding: '2px 4px',
                  borderRadius: 6,
                  fontSize: 11,
                  color: 'var(--text-muted)',
                }}
              >
                <span
                  data-testid="chat-model-label"
                  style={{
                    overflow: 'hidden',
                    textOverflow: 'ellipsis',
                    whiteSpace: 'nowrap',
                  }}
                >
                  {selectedModelLabel}
                </span>
                <ChevronsUpDown size={11} style={{ flexShrink: 0, opacity: 0.65 }} />
                <select
                  aria-label="选择问答模型"
                  value={selectedModelVal}
                  onChange={(e) => setSelectedModelVal(e.target.value)}
                  style={{
                    position: 'absolute',
                    inset: 0,
                    width: '100%',
                    height: '100%',
                    opacity: 0,
                    cursor: 'pointer',
                  }}
                >
                  <option value="">{defaultQaModel ? `默认 (${defaultQaModel})` : '自动选择模型'}</option>
                  {availableModelOptions.map((opt) => (
                    <option key={`${opt.providerId}::${opt.model}`} value={`${opt.providerId}::${opt.model}`}>
                      {opt.model} · {opt.providerName}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div style={{ display: 'flex', alignItems: 'center', gap: 7, flexShrink: 0 }}>
              {/* 动态模型上下文占用空间小圆环 */}
              <div
                data-testid="chat-context-usage-ring"
                title={`模型 ${activeModelName} · 上下文窗口 ${ctxLimitLabel} · 当前已占用 ${usedTokens.toLocaleString()} tokens (${usedPctLabel})`}
                style={{ display: 'inline-flex', alignItems: 'center', gap: 3, cursor: 'help' }}
              >
                <svg width="20" height="20" viewBox="0 0 22 22">
                  <circle cx="11" cy="11" r={radius} fill="none" stroke="rgba(148,163,184,0.22)" strokeWidth="2.4" />
                  {arcPct > 0 && (
                    <circle
                      cx="11"
                      cy="11"
                      r={radius}
                      fill="none"
                      stroke={ringColor}
                      strokeWidth="2.4"
                      strokeLinecap="round"
                      strokeDasharray={circ}
                      strokeDashoffset={dashOffset}
                      transform="rotate(-90 11 11)"
                      style={{ transition: 'stroke-dashoffset 0.35s ease' }}
                    />
                  )}
                </svg>
                <span data-testid="chat-context-usage-pct" style={{ fontSize: 10, color: 'var(--text-muted)' }}>
                  {usedPctLabel}
                </span>
              </div>

              <button
                type="button"
                disabled={(!question.trim() && contextItems.length === 0 && attachments.length === 0) || streaming}
                onClick={() => void sendQuestion()}
                style={{
                  width: 26,
                  height: 26,
                  borderRadius: '50%',
                  border: 'none',
                  background:
                    (question.trim() || contextItems.length > 0 || attachments.length > 0) && !streaming
                      ? 'var(--accent-blue)'
                      : 'var(--bg-subtle-fill)',
                  color:
                    (question.trim() || contextItems.length > 0 || attachments.length > 0) && !streaming
                      ? '#fff'
                      : 'var(--text-muted)',
                  display: 'inline-flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  cursor:
                    (question.trim() || contextItems.length > 0 || attachments.length > 0) && !streaming
                      ? 'pointer'
                      : 'default',
                }}
              >
                <ArrowUp size={14} />
              </button>
            </div>
          </div>
        </div>
      </div>

      <style>{`
        .chat-markdown p { margin: 5px 0; }
        .chat-markdown ul, .chat-markdown ol { margin: 4px 0; padding-left: 18px; }
      `}</style>
    </div>
  );
};
