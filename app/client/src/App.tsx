import { useCallback, useEffect, useRef, useState } from 'react';
import { HelpDialog } from './components/HelpDialog';
import { ImageLightbox, ItemDetailDialog } from './components/ItemDetailDialog';
import { LoginForm } from './components/LoginForm';
import { OrbitStage, type StagePhase } from './components/OrbitStage';
import { ReadingView } from './components/ReadingView';
import { ScenesDialog } from './components/ScenesDialog';
import { Sidebar, type StageViewMode } from './components/Sidebar';
import { fetchEntrances, sendFeedback, streamChat } from './lib/api';
import { appendDraftPrompt, fillEntrancePrompt } from './lib/format';
import type {
  ChatTurn,
  Entrance,
  ImageAsset,
  ItemCard,
  LookCard,
  UploadedImage,
  VoteValue,
} from './types';

function createTurnId(): string {
  return `turn-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
}

export function App() {
  // 同时收到的 401 共用一个登录表单，成功后各自恢复请求。
  const [resume, setResume] = useState<(() => void) | null>(null);
  const pendingLogin = useRef<Promise<void> | null>(null);
  const requestLogin = useCallback(() => {
    pendingLogin.current ??= new Promise<void>((resolve) => setResume(() => resolve));
    return pendingLogin.current;
  }, []);

  const [sidebarExpanded, setSidebarExpanded] = useState(false);
  const [viewMode, setViewMode] = useState<StageViewMode>('space');
  const [phase, setPhase] = useState<StagePhase>('idle');
  const [phaseStartedAt, setPhaseStartedAt] = useState(0);

  const [entrances, setEntrances] = useState<Entrance[]>([]);
  const [entrancesLoading, setEntrancesLoading] = useState(true);
  const [entrancesError, setEntrancesError] = useState<string | null>(null);

  const [scenesOpen, setScenesOpen] = useState(false);
  const [helpOpen, setHelpOpen] = useState(false);

  const [draft, setDraft] = useState('');
  const [upload, setUpload] = useState<UploadedImage | null>(null);
  const [hintMessage, setHintMessage] = useState<string | null>(null);
  const [hintIsError, setHintIsError] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [flashingCardId, setFlashingCardId] = useState<string | null>(null);

  const [conversationId, setConversationId] = useState<string | null>(null);
  const [turns, setTurns] = useState<ChatTurn[]>([]);
  const [followDraft, setFollowDraft] = useState('');
  const [followImage, setFollowImage] = useState<UploadedImage | null>(null);
  const [followWarning, setFollowWarning] = useState<string | null>(null);

  const [detailState, setDetailState] = useState<{
    item: ItemCard;
    look: LookCard | null;
  } | null>(null);
  const [lightboxState, setLightboxState] = useState<{
    image: ImageAsset;
    title: string;
  } | null>(null);

  const stageRef = useRef<HTMLDivElement>(null);
  const ideaInputRef = useRef<HTMLInputElement>(null);
  const resetButtonRef = useRef<HTMLButtonElement>(null);
  const followInputRef = useRef<HTMLInputElement>(null);
  const detailTriggerRef = useRef<HTMLElement | null>(null);
  const lightboxTriggerRef = useRef<HTMLElement | null>(null);

  const hintTimerRef = useRef<number | null>(null);
  const flashTimerRef = useRef<number | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const sessionTokenRef = useRef(0);

  const showHint = useCallback((message: string, isError = false) => {
    setHintMessage(message);
    setHintIsError(isError);
    if (hintTimerRef.current !== null) {
      window.clearTimeout(hintTimerRef.current);
      hintTimerRef.current = null;
    }
    if (!isError) {
      hintTimerRef.current = window.setTimeout(() => {
        setHintMessage(null);
        setHintIsError(false);
        hintTimerRef.current = null;
      }, 3400);
    }
  }, []);

  const handleDraftChange = useCallback(
    (value: string) => {
      setDraft(value);
      if (hintMessage) {
        if (hintTimerRef.current !== null) {
          window.clearTimeout(hintTimerRef.current);
          hintTimerRef.current = null;
        }
        setHintMessage(null);
        setHintIsError(false);
      }
    },
    [hintMessage],
  );

  const loadEntrances = useCallback(async () => {
    setEntrancesLoading(true);
    setEntrancesError(null);
    try {
      const list = await fetchEntrances(undefined, requestLogin);
      setEntrances(list);
    } catch {
      setEntrancesError('场景入口加载失败，可以直接在下方输入框写下需求。');
    } finally {
      setEntrancesLoading(false);
    }
  }, [requestLogin]);

  useEffect(() => {
    void loadEntrances();
  }, [loadEntrances]);

  // Sync body class with stage phase for dark/light theme transitions
  useEffect(() => {
    if (phase === 'collecting' || phase === 'returning') {
      document.body.className = 'transit';
    } else if (phase === 'waking' || phase === 'done') {
      document.body.className = 'done';
    } else {
      document.body.className = '';
    }
  }, [phase]);

  // Cleanup on unmount
  useEffect(() => {
    return () => {
      abortRef.current?.abort();
      if (hintTimerRef.current !== null) window.clearTimeout(hintTimerRef.current);
      if (flashTimerRef.current !== null) window.clearTimeout(flashTimerRef.current);
    };
  }, []);

  const cancelActiveStream = useCallback(() => {
    sessionTokenRef.current += 1;
    abortRef.current?.abort();
    abortRef.current = null;
    setSubmitting(false);
    setTurns((prev) => {
      if (!prev.some((t) => t.status === 'streaming')) return prev;
      return prev.map((t) =>
        t.status === 'streaming'
          ? {
              ...t,
              stage: null,
              status: 'error',
              errorMessage: '已中断',
            }
          : t,
      );
    });
  }, []);

  const returnToEditImmediately = useCallback(() => {
    cancelActiveStream();
    setFollowImage(null);
    setFollowDraft('');
    setFollowWarning(null);
    setDetailState(null);
    setLightboxState(null);
    setConversationId(null);
    setTurns([]);
    setPhase('idle');
    window.setTimeout(() => {
      ideaInputRef.current?.focus({ preventScroll: true });
    }, 0);
  }, [cancelActiveStream]);

  const handleReturnToEdit = useCallback(() => {
    const reduced =
      typeof window !== 'undefined' &&
      typeof window.matchMedia === 'function' &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    cancelActiveStream();
    setFollowImage(null);
    setFollowDraft('');
    setFollowWarning(null);
    setDetailState(null);
    setLightboxState(null);
    setConversationId(null);
    setTurns([]);

    if (reduced || phase === 'idle') {
      setPhase('idle');
      window.setTimeout(() => {
        ideaInputRef.current?.focus({ preventScroll: true });
      }, 0);
      return;
    }

    setPhaseStartedAt(performance.now());
    setPhase('returning');
  }, [cancelActiveStream, phase]);

  // Global Esc handling when no modal dialog is open
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (pendingLogin.current || e.key !== 'Escape') return;
      if (lightboxState || detailState || scenesOpen || helpOpen) return;
      if (phase !== 'idle') {
        returnToEditImmediately();
      } else if (submitting) {
        cancelActiveStream();
        window.setTimeout(() => {
          ideaInputRef.current?.focus({ preventScroll: true });
        }, 0);
      } else if (sidebarExpanded) {
        setSidebarExpanded(false);
      } else if (viewMode !== 'space') {
        setViewMode('space');
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [
    lightboxState,
    detailState,
    scenesOpen,
    helpOpen,
    phase,
    submitting,
    sidebarExpanded,
    viewMode,
    cancelActiveStream,
    returnToEditImmediately,
  ]);

  const handleSelectEntrance = useCallback(
    (entrance: Entrance, fromDialog = false) => {
      if (submitting) return;
      const filled = fillEntrancePrompt(entrance);
      const appended = appendDraftPrompt(draft, filled);
      if (!appended.ok) {
        showHint(appended.reason);
        if (fromDialog) setScenesOpen(false);
        ideaInputRef.current?.focus();
        return;
      }
      setDraft(appended.value);
      if (fromDialog) {
        setScenesOpen(false);
        if (phase !== 'idle') {
          returnToEditImmediately();
        }
      } else {
        setFlashingCardId(entrance.id);
        if (flashTimerRef.current !== null) {
          window.clearTimeout(flashTimerRef.current);
        }
        flashTimerRef.current = window.setTimeout(() => {
          setFlashingCardId(null);
          flashTimerRef.current = null;
        }, 450);
      }
      window.setTimeout(() => {
        ideaInputRef.current?.focus();
      }, 0);
    },
    [submitting, draft, phase, returnToEditImmediately, showHint],
  );

  const runChatTurn = useCallback(
    async (params: {
      message: string;
      imageFile: File | null;
      previewUrl: string | null;
      useConversationId: string | null;
      replaceTurnLocalId?: string;
      resetThread?: boolean;
      onAccepted?: () => void;
      onRejected?: (message: string) => void;
    }) => {
      cancelActiveStream();
      const token = sessionTokenRef.current;
      const controller = new AbortController();
      abortRef.current = controller;
      setSubmitting(true);

      const localId = params.replaceTurnLocalId ?? createTurnId();
      let turnInserted = Boolean(params.replaceTurnLocalId);

      const buildFreshTurn = (): ChatTurn => ({
        localId,
        messageId: null,
        userText: params.message,
        userImageUrl: params.previewUrl,
        userImageFile: params.imageFile,
        answerText: '',
        stage: 'understanding',
        cards: null,
        activeLookIndex: 0,
        status: 'streaming',
        errorMessage: null,
        vote: null,
        votePending: false,
        voteError: null,
        firstDeltaVisibleAt: null,
      });

      if (params.replaceTurnLocalId) {
        const freshTurn = buildFreshTurn();
        setTurns((prev) => prev.map((t) => (t.localId === localId ? freshTurn : t)));
      }

      const ensureTurnInserted = () => {
        if (turnInserted) return;
        turnInserted = true;
        const freshTurn = buildFreshTurn();
        setTurns((prev) => (params.resetThread ? [freshTurn] : [...prev, freshTurn]));
        params.onAccepted?.();
      };

      let metaConversationId: string | null = null;

      try {
        const result = await streamChat({
          message: params.message,
          image: params.imageFile,
          conversationId: params.useConversationId,
          signal: controller.signal,
          requestLogin,
          onAccepted: () => {
            if (sessionTokenRef.current !== token) return;
            setSubmitting(false);
            ensureTurnInserted();
          },
          onEvent: (ev) => {
            if (sessionTokenRef.current !== token) return;
            if (!turnInserted) return;

            if (ev.type === 'meta') {
              metaConversationId = ev.data.conversation_id;
              setTurns((prev) =>
                prev.map((t) =>
                  t.localId === localId
                    ? { ...t, messageId: ev.data.message_id }
                    : t,
                ),
              );
              return;
            }

            if (ev.type === 'status') {
              setTurns((prev) =>
                prev.map((t) =>
                  t.localId === localId ? { ...t, stage: ev.data.stage } : t,
                ),
              );
              return;
            }

            if (ev.type === 'delta') {
              const text = ev.data.text ?? '';
              if (!text) return;
              const now = performance.now();
              setTurns((prev) =>
                prev.map((t) =>
                  t.localId === localId
                    ? {
                        ...t,
                        answerText: t.answerText + text,
                        firstDeltaVisibleAt:
                          t.firstDeltaVisibleAt ?? (text.trim() ? now : null),
                      }
                    : t,
                ),
              );
              return;
            }

            if (ev.type === 'cards') {
              setTurns((prev) =>
                prev.map((t) =>
                  t.localId === localId
                    ? { ...t, cards: ev.data, activeLookIndex: 0 }
                    : t,
                ),
              );
              return;
            }

            if (ev.type === 'done') {
              if (metaConversationId) {
                setConversationId(metaConversationId);
              }
              setTurns((prev) =>
                prev.map((t) =>
                  t.localId === localId
                    ? {
                        ...t,
                        messageId: ev.data.message_id || t.messageId,
                        stage: null,
                        status: 'done',
                      }
                    : t,
                ),
              );
              return;
            }

            if (ev.type === 'error') {
              setTurns((prev) =>
                prev.map((t) =>
                  t.localId === localId
                    ? {
                        ...t,
                        stage: null,
                        status: 'error',
                        errorMessage:
                          ev.data.message || '这次搭配没能完成，请稍后重试。',
                      }
                    : t,
                ),
              );
            }
          },
        });

        if (sessionTokenRef.current !== token) return;
        if (result.rejectedStatus && result.errorMessage && params.onRejected) {
          params.onRejected(result.errorMessage);
        }
      } finally {
        if (sessionTokenRef.current === token) {
          setSubmitting(false);
        }
      }
    },
    [cancelActiveStream, requestLogin],
  );

  const handleFirstSubmit = useCallback(() => {
    if (submitting) return;
    const message = draft.trim();
    const imageFile = upload?.file ?? null;
    if (!message && !imageFile) return;

    void runChatTurn({
      message,
      imageFile,
      previewUrl: upload?.previewUrl ?? null,
      useConversationId: null,
      resetThread: true,
      onAccepted: () => {
        setSidebarExpanded(false);
        setHintMessage(null);
        setHintIsError(false);
        setConversationId(null);
        setPhaseStartedAt(performance.now());
        setPhase('collecting');
      },
      onRejected: (errMsg) => {
        showHint(errMsg, true);
        window.setTimeout(() => {
          ideaInputRef.current?.focus({ preventScroll: true });
        }, 0);
      },
    });
  }, [submitting, draft, upload, runChatTurn, showHint]);

  const handleFollowUpSubmit = useCallback(() => {
    if (submitting) return;
    const message = followDraft.trim();
    const imageFile = followImage?.file ?? null;
    if (!message && !imageFile) return;

    void runChatTurn({
      message,
      imageFile,
      previewUrl: followImage?.previewUrl ?? null,
      useConversationId: conversationId,
      onAccepted: () => {
        setFollowImage(null);
        setFollowDraft('');
        setFollowWarning(null);
      },
      onRejected: (errMsg) => {
        setFollowWarning(errMsg);
        window.setTimeout(() => {
          followInputRef.current?.focus({ preventScroll: true });
        }, 0);
      },
    });
  }, [submitting, followDraft, followImage, conversationId, runChatTurn]);

  const handleRetryTurn = useCallback(
    (turnLocalId: string) => {
      if (submitting || turns.some((t) => t.status === 'streaming')) return;
      const lastTurn = turns[turns.length - 1];
      if (!lastTurn || lastTurn.localId !== turnLocalId) return;
      void runChatTurn({
        message: lastTurn.userText,
        imageFile: lastTurn.userImageFile,
        previewUrl: lastTurn.userImageUrl,
        useConversationId: conversationId,
        replaceTurnLocalId: lastTurn.localId,
      });
    },
    [submitting, turns, conversationId, runChatTurn],
  );

  const handleEditFailedTurn = useCallback(
    (turnLocalId: string) => {
      const target = turns.find((t) => t.localId === turnLocalId);
      if (!target) return;
      const image = target.userImageFile && target.userImageUrl
        ? { file: target.userImageFile, previewUrl: target.userImageUrl }
        : null;
      const isFirstTurnOnly = turns.length === 1 && !conversationId;
      if (isFirstTurnOnly) {
        setDraft(target.userText);
        setUpload(image);
        returnToEditImmediately();
        return;
      }

      setFollowDraft(target.userText);
      setFollowImage(image);
      window.setTimeout(() => {
        followInputRef.current?.focus();
      }, 0);
    },
    [turns, conversationId, returnToEditImmediately],
  );

  const handleVote = useCallback(
    async (turnLocalId: string, vote: VoteValue) => {
      const target = turns.find((t) => t.localId === turnLocalId);
      if (!target || !target.messageId || target.votePending) return;
      const previousVote = target.vote;

      setTurns((prev) =>
        prev.map((t) =>
          t.localId === turnLocalId
            ? { ...t, vote, votePending: true, voteError: null }
            : t,
        ),
      );

      try {
        await sendFeedback(target.messageId, vote, requestLogin);
        setTurns((prev) =>
          prev.map((t) =>
            t.localId === turnLocalId
              ? { ...t, votePending: false, voteError: null }
              : t,
          ),
        );
      } catch {
        setTurns((prev) =>
          prev.map((t) =>
            t.localId === turnLocalId
              ? {
                  ...t,
                  vote: previousVote,
                  votePending: false,
                  voteError: '反馈未保存，请重试',
                }
              : t,
          ),
        );
      }
    },
    [turns, requestLogin],
  );

  const handleChangeLookIndex = useCallback(
    (turnLocalId: string, nextIndex: number) => {
      setTurns((prev) =>
        prev.map((t) =>
          t.localId === turnLocalId ? { ...t, activeLookIndex: nextIndex } : t,
        ),
      );
    },
    [],
  );

  if (resume) {
    return <LoginForm onSuccess={() => {
      pendingLogin.current = null;
      setResume(null);
      resume();
    }} />;
  }

  const isStreaming = turns.some((t) => t.status === 'streaming');
  const inReading = phase === 'waking' || phase === 'done';
  const sidebarLocked = phase === 'collecting' || phase === 'returning';

  return (
    <>
      <Sidebar
        expanded={sidebarExpanded}
        onToggleExpand={() => setSidebarExpanded((v) => !v)}
        viewMode={viewMode}
        inReading={inReading}
        disabled={sidebarLocked}
        onCompose={() => {
          setSidebarExpanded(false);
          if (phase !== 'idle') {
            returnToEditImmediately();
          } else {
            ideaInputRef.current?.focus();
          }
        }}
        onSelectView={(mode) => {
          setSidebarExpanded(false);
          if (phase !== 'idle') {
            returnToEditImmediately();
          }
          setViewMode(mode);
        }}
        onOpenScenes={() => {
          setSidebarExpanded(false);
          setScenesOpen(true);
        }}
      />

      <OrbitStage
        stageRef={stageRef}
        entrances={entrances}
        viewMode={viewMode}
        phase={phase}
        phaseStartedAt={phaseStartedAt}
        dialogsOpen={scenesOpen || helpOpen || Boolean(detailState) || Boolean(lightboxState)}
        draft={draft}
        upload={upload}
        hintMessage={hintMessage}
        hintIsError={hintIsError}
        submitting={submitting}
        flashingCardId={flashingCardId}
        ideaInputRef={ideaInputRef}
        onDraftChange={handleDraftChange}
        onUploadChange={setUpload}
        onShowHint={showHint}
        onSelectEntrance={(entry) => handleSelectEntrance(entry, false)}
        onSubmit={handleFirstSubmit}
        onOpenHelp={() => setHelpOpen(true)}
        onTransitionCut={(awaken) => {
          setPhase(awaken ? 'waking' : 'done');
          window.setTimeout(() => {
            resetButtonRef.current?.focus({ preventScroll: true });
          }, 0);
        }}
        onTransitionRevealed={() => setPhase('done')}
        onReturnComplete={() => {
          setPhase('idle');
          window.setTimeout(() => {
            ideaInputRef.current?.focus({ preventScroll: true });
          }, 0);
        }}
      >
        <ReadingView
          visible={inReading}
          turns={turns}
          isStreaming={isStreaming}
          isSubmitting={submitting}
          followDraft={followDraft}
          followImage={followImage}
          followWarning={followWarning}
          onFollowDraftChange={setFollowDraft}
          onFollowImageChange={setFollowImage}
          onFollowWarning={setFollowWarning}
          onSubmitFollowUp={handleFollowUpSubmit}
          onReturnToEdit={handleReturnToEdit}
          onChangeLookIndex={handleChangeLookIndex}
          onOpenItemDetail={(item, look, trigger) => {
            detailTriggerRef.current = trigger;
            setDetailState({ item, look });
          }}
          onOpenLightbox={(image, title, trigger) => {
            lightboxTriggerRef.current = trigger;
            setLightboxState({ image, title });
          }}
          onVote={handleVote}
          onRetryTurn={handleRetryTurn}
          onEditFailedTurn={handleEditFailedTurn}
          resetButtonRef={resetButtonRef}
          followInputRef={followInputRef}
        />
      </OrbitStage>

      <ScenesDialog
        open={scenesOpen}
        entrances={entrances}
        loading={entrancesLoading}
        error={entrancesError}
        onRetry={() => void loadEntrances()}
        onSelect={(entry) => handleSelectEntrance(entry, true)}
        onClose={() => setScenesOpen(false)}
      />

      <HelpDialog open={helpOpen} onClose={() => setHelpOpen(false)} />

      <ItemDetailDialog
        item={detailState?.item ?? null}
        look={detailState?.look ?? null}
        onClose={() => {
          setDetailState(null);
          window.setTimeout(() => {
            detailTriggerRef.current?.focus({ preventScroll: true });
          }, 0);
        }}
        onOpenLightbox={(image, title) => {
          lightboxTriggerRef.current = null;
          setLightboxState({ image, title });
        }}
      />

      <ImageLightbox
        image={lightboxState?.image ?? null}
        title={lightboxState?.title ?? ''}
        onClose={() => {
          setLightboxState(null);
          if (!detailState) {
            window.setTimeout(() => {
              lightboxTriggerRef.current?.focus({ preventScroll: true });
            }, 0);
          }
        }}
      />
    </>
  );
}

export default App;
