import { useCallback, useEffect, useRef, useState } from 'react';
import { HelpDialog } from './components/HelpDialog';
import { ImageLightbox, ItemDetailDialog } from './components/ItemDetailDialog';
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
  const turnImageUrlsRef = useRef<Set<string>>(new Set());

  const showHint = useCallback((message: string) => {
    setHintMessage(message);
    if (hintTimerRef.current !== null) {
      window.clearTimeout(hintTimerRef.current);
    }
    hintTimerRef.current = window.setTimeout(() => {
      setHintMessage(null);
      hintTimerRef.current = null;
    }, 3400);
  }, []);

  const loadEntrances = useCallback(async () => {
    setEntrancesLoading(true);
    setEntrancesError(null);
    try {
      const list = await fetchEntrances();
      setEntrances(list);
    } catch {
      setEntrancesError('场景入口加载失败，可以直接在下方输入框写下需求。');
    } finally {
      setEntrancesLoading(false);
    }
  }, []);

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
      turnImageUrlsRef.current.forEach((url) => URL.revokeObjectURL(url));
    };
  }, []);

  const releaseTurnImages = useCallback(() => {
    turnImageUrlsRef.current.forEach((url) => URL.revokeObjectURL(url));
    turnImageUrlsRef.current.clear();
  }, []);

  const cancelActiveStream = useCallback(() => {
    sessionTokenRef.current += 1;
    abortRef.current?.abort();
    abortRef.current = null;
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
    releaseTurnImages();
    if (followImage) {
      URL.revokeObjectURL(followImage.previewUrl);
      setFollowImage(null);
    }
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
  }, [cancelActiveStream, releaseTurnImages, followImage]);

  const handleReturnToEdit = useCallback(() => {
    const reduced =
      typeof window !== 'undefined' &&
      typeof window.matchMedia === 'function' &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    cancelActiveStream();
    releaseTurnImages();
    if (followImage) {
      URL.revokeObjectURL(followImage.previewUrl);
      setFollowImage(null);
    }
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
  }, [cancelActiveStream, releaseTurnImages, followImage, phase]);

  // Global Esc handling when no modal dialog is open
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return;
      if (lightboxState || detailState || scenesOpen || helpOpen) return;
      if (phase !== 'idle') {
        returnToEditImmediately();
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
    sidebarExpanded,
    viewMode,
    returnToEditImmediately,
  ]);

  const handleSelectEntrance = useCallback(
    (entrance: Entrance, fromDialog = false) => {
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
    [draft, phase, returnToEditImmediately, showHint],
  );

  const runChatTurn = useCallback(
    async (params: {
      message: string;
      imageFile: File | null;
      existingImageUrl?: string | null;
      useConversationId: string | null;
      replaceTurnLocalId?: string;
    }) => {
      cancelActiveStream();
      const token = sessionTokenRef.current;
      const controller = new AbortController();
      abortRef.current = controller;

      let turnImageUrl: string | null = params.existingImageUrl ?? null;
      if (!turnImageUrl && params.imageFile) {
        turnImageUrl = URL.createObjectURL(params.imageFile);
        turnImageUrlsRef.current.add(turnImageUrl);
      }

      const localId = params.replaceTurnLocalId ?? createTurnId();
      const freshTurn: ChatTurn = {
        localId,
        messageId: null,
        userText: params.message,
        userImageUrl: turnImageUrl,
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
      };

      setTurns((prev) => {
        if (params.replaceTurnLocalId) {
          return prev.map((t) => (t.localId === localId ? freshTurn : t));
        }
        return [...prev, freshTurn];
      });

      let metaConversationId: string | null = null;

      await streamChat({
        message: params.message,
        image: params.imageFile,
        conversationId: params.useConversationId,
        signal: controller.signal,
        onEvent: (ev) => {
          if (sessionTokenRef.current !== token) return;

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
    },
    [cancelActiveStream],
  );

  const handleFirstSubmit = useCallback(() => {
    const message = draft.trim();
    const imageFile = upload?.file ?? null;
    if (!message && !imageFile) return;

    setSidebarExpanded(false);
    setHintMessage(null);
    setConversationId(null);
    setTurns([]);
    setPhaseStartedAt(performance.now());
    setPhase('collecting');

    void runChatTurn({
      message,
      imageFile,
      useConversationId: null,
    });
  }, [draft, upload, runChatTurn]);

  const handleFollowUpSubmit = useCallback(() => {
    const message = followDraft.trim();
    const imageFile = followImage?.file ?? null;
    if (!message && !imageFile) return;

    if (followImage) {
      URL.revokeObjectURL(followImage.previewUrl);
      setFollowImage(null);
    }
    setFollowDraft('');
    setFollowWarning(null);

    void runChatTurn({
      message,
      imageFile,
      useConversationId: conversationId,
    });
  }, [followDraft, followImage, conversationId, runChatTurn]);

  const handleRetryTurn = useCallback(
    (turnLocalId: string) => {
      if (turns.some((t) => t.status === 'streaming')) return;
      const lastTurn = turns[turns.length - 1];
      if (!lastTurn || lastTurn.localId !== turnLocalId) return;
      void runChatTurn({
        message: lastTurn.userText,
        imageFile: lastTurn.userImageFile,
        existingImageUrl: lastTurn.userImageUrl,
        useConversationId: conversationId,
        replaceTurnLocalId: lastTurn.localId,
      });
    },
    [turns, conversationId, runChatTurn],
  );

  const handleEditFailedTurn = useCallback(
    (turnLocalId: string) => {
      const target = turns.find((t) => t.localId === turnLocalId);
      if (!target) return;
      const isFirstTurnOnly = turns.length === 1 && !conversationId;
      if (isFirstTurnOnly) {
        setDraft(target.userText);
        if (target.userImageFile) {
          const previewUrl = URL.createObjectURL(target.userImageFile);
          if (upload) URL.revokeObjectURL(upload.previewUrl);
          setUpload({ file: target.userImageFile, previewUrl });
        }
        returnToEditImmediately();
        return;
      }

      setFollowDraft(target.userText);
      if (target.userImageFile) {
        const previewUrl = URL.createObjectURL(target.userImageFile);
        if (followImage) URL.revokeObjectURL(followImage.previewUrl);
        setFollowImage({ file: target.userImageFile, previewUrl });
      }
      window.setTimeout(() => {
        followInputRef.current?.focus();
      }, 0);
    },
    [turns, conversationId, upload, followImage, returnToEditImmediately],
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
        await sendFeedback(target.messageId, vote);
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
    [turns],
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
        flashingCardId={flashingCardId}
        ideaInputRef={ideaInputRef}
        onDraftChange={setDraft}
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
