import { useEffect, useRef, useState } from 'react';
import { validateImageFile } from '../lib/api';
import {
  LONG_REQUEST_THRESHOLD,
  MAX_DRAFT_LENGTH,
  filterVisibleGaps,
  getDraftLimitState,
  getItemDisplayLink,
  getItemDisplayPrice,
  getRoleTag,
  getStatusLabel,
  shouldUseFullLayout,
} from '../lib/format';
import type {
  ChatTurn,
  ImageAsset,
  ItemCard,
  LookCard,
  UploadedImage,
  VoteValue,
} from '../types';
import {
  IconArrowUp,
  IconBack,
  IconChevronLeft,
  IconChevronRight,
  IconClose,
  IconPlus,
  IconThumb,
} from './Icons';
import { SafeText } from './SafeText';

interface ReadingViewProps {
  visible: boolean;
  turns: ChatTurn[];
  isStreaming: boolean;
  isSubmitting?: boolean;
  followDraft: string;
  followImage: UploadedImage | null;
  followWarning: string | null;
  onFollowDraftChange: (value: string) => void;
  onFollowImageChange: (image: UploadedImage | null) => void;
  onFollowWarning: (message: string | null) => void;
  onSubmitFollowUp: () => void;
  onReturnToEdit: () => void;
  onChangeLookIndex: (turnLocalId: string, nextIndex: number) => void;
  onOpenItemDetail: (item: ItemCard, look: LookCard | null, trigger: HTMLElement | null) => void;
  onOpenLightbox: (image: ImageAsset, title: string, trigger: HTMLElement | null) => void;
  onVote: (turnLocalId: string, vote: VoteValue) => void;
  onRetryTurn: (turnLocalId: string) => void;
  onEditFailedTurn: (turnLocalId: string) => void;
  resetButtonRef?: React.RefObject<HTMLButtonElement | null>;
  followInputRef?: React.RefObject<HTMLInputElement | null>;
}

interface TurnArticleProps {
  turn: ChatTurn;
  isStreaming: boolean;
  canRetry: boolean;
  onChangeLookIndex: (turnLocalId: string, nextIndex: number) => void;
  onOpenItemDetail: (item: ItemCard, look: LookCard | null, trigger: HTMLElement | null) => void;
  onOpenLightbox: (image: ImageAsset, title: string, trigger: HTMLElement | null) => void;
  onVote: (turnLocalId: string, vote: VoteValue) => void;
  onRetryTurn: (turnLocalId: string) => void;
  onEditFailedTurn: (turnLocalId: string) => void;
}

function TurnArticle({
  turn,
  isStreaming,
  canRetry,
  onChangeLookIndex,
  onOpenItemDetail,
  onOpenLightbox,
  onVote,
  onRetryTurn,
  onEditFailedTurn,
}: TurnArticleProps) {
  const [brokenImages, setBrokenImages] = useState<Record<string, boolean>>({});
  const resultRef = useRef<HTMLDivElement>(null);
  const dragStartX = useRef<number | null>(null);
  const pendingFocusSlot = useRef<number | null>(null);

  const looks = turn.cards?.looks ?? [];
  const allItems = turn.cards?.items ?? [];
  const itemById = new Map(allItems.map((it) => [it.id, it]));

  const hasLooks = looks.length > 0;
  const safeLookIndex = hasLooks
    ? ((turn.activeLookIndex % looks.length) + looks.length) % looks.length
    : 0;
  const activeLook = hasLooks ? looks[safeLookIndex] : null;

  const lookItems: ItemCard[] = activeLook
    ? activeLook.item_ids
        .map((id) => itemById.get(id))
        .filter((it): it is ItemCard => Boolean(it))
    : allItems;

  const linkedItemIds = new Set(looks.flatMap((l) => l.item_ids));
  const standaloneItems = hasLooks
    ? allItems.filter((it) => !linkedItemIds.has(it.id))
    : [];

  const fullLayout = shouldUseFullLayout(lookItems);
  const hasCardsSection = hasLooks || lookItems.length > 0;
  const visibleGaps = filterVisibleGaps(turn.cards?.gaps, turn.answerText);
  const isLongRequest = turn.userText.length > LONG_REQUEST_THRESHOLD;
  const statusLabel = turn.status === 'streaming' ? getStatusLabel(turn.stage) : '';

  useEffect(() => {
    if (pendingFocusSlot.current === null) return;
    const slot = pendingFocusSlot.current;
    pendingFocusSlot.current = null;
    const container = resultRef.current;
    if (!container) return;
    const buttons = Array.from(
      container.querySelectorAll<HTMLButtonElement>('[data-item-slot]'),
    );
    if (buttons.length > 0) {
      const target = buttons[Math.min(slot, buttons.length - 1)];
      target.focus({ preventScroll: true });
    }
  }, [safeLookIndex]);

  const stepLook = (delta: number, keepSlot: number | null = null) => {
    if (looks.length <= 1) return;
    if (keepSlot !== null) {
      pendingFocusSlot.current = keepSlot;
    }
    const next = (safeLookIndex + delta + looks.length) % looks.length;
    onChangeLookIndex(turn.localId, next);
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLDivElement>) => {
    if (looks.length <= 1) return;
    const target = e.target as HTMLElement | null;
    if (
      target &&
      (target.tagName === 'INPUT' ||
        target.tagName === 'TEXTAREA' ||
        target.isContentEditable)
    ) {
      return;
    }
    if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
      e.preventDefault();
      const slotAttr = target?.closest<HTMLElement>('[data-item-slot]')?.dataset.itemSlot;
      const slotIndex = slotAttr !== undefined ? Number(slotAttr) : null;
      stepLook(e.key === 'ArrowRight' ? 1 : -1, Number.isFinite(slotIndex) ? slotIndex : null);
    }
  };

  const handlePointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    if (looks.length <= 1) return;
    dragStartX.current = e.clientX;
  };

  const handlePointerUp = (e: React.PointerEvent<HTMLDivElement>) => {
    if (dragStartX.current === null || looks.length <= 1) return;
    const dx = e.clientX - dragStartX.current;
    dragStartX.current = null;
    if (Math.abs(dx) > 48) {
      stepLook(dx < 0 ? 1 : -1);
    }
  };

  const renderVoteControls = () => {
    if (turn.status !== 'done' || !turn.messageId) return null;
    return (
      <div className="votes">
        <button
          type="button"
          aria-label="赞"
          aria-pressed={turn.vote === 'up'}
          disabled={turn.votePending}
          onClick={() => onVote(turn.localId, 'up')}
        >
          <IconThumb />
        </button>
        <button
          type="button"
          aria-label="踩"
          aria-pressed={turn.vote === 'down'}
          disabled={turn.votePending}
          onClick={() => onVote(turn.localId, 'down')}
        >
          <IconThumb />
        </button>
        {turn.voteError && (
          <span className="feedback-message" role="alert">
            {turn.voteError}
          </span>
        )}
      </div>
    );
  };

  const renderRequestHeading = () => (
    <h2 className={`request${isLongRequest ? ' long' : ''}`}>
      {turn.userImageUrl && (
        <img src={turn.userImageUrl} alt="上传的参考图" />
      )}
      {turn.userText || '参考图片搭配需求'}
    </h2>
  );

  const renderBodyContent = () => (
    <>
      <SafeText text={turn.answerText} className="answer" />
      {activeLook?.styling_note && (
        <p className="styling">{activeLook.styling_note}</p>
      )}
      {visibleGaps.map((gap, idx) => (
        <p key={idx} className="gap">
          {gap}
        </p>
      ))}
      {statusLabel && (
        <p className="progress" role="status" aria-live="polite">
          {statusLabel}
        </p>
      )}
      {turn.status === 'error' && (
        <div className="failure" role="alert">
          <p>{turn.errorMessage || '这次搭配没能完成，请稍后重试。'}（回答未完成）</p>
          <div className="failureActions">
            {canRetry && (
              <button
                type="button"
                disabled={isStreaming}
                onClick={() => onRetryTurn(turn.localId)}
              >
                重试
              </button>
            )}
            <button type="button" onClick={() => onEditFailedTurn(turn.localId)}>
              修改需求
            </button>
          </div>
        </div>
      )}
    </>
  );

  const renderLookImage = (look: LookCard) => {
    const src = look.image?.w1200 || look.image?.w480 || null;
    const key = `look-${look.id}`;
    const hasImg = Boolean(src && !brokenImages[key]);
    if (!hasImg) {
      return (
        <div className="lookButton lookPlaceholderBox">
          <div className="lookPicture">
            <div>
              <strong>搭配图待补</strong>
              <p className="lookFallbackTitle">{look.title}</p>
            </div>
          </div>
        </div>
      );
    }
    return (
      <button
        type="button"
        className="lookButton"
        aria-label={`查看大图：${look.title}`}
        onClick={(e) => onOpenLightbox(look.image!, look.title, e.currentTarget)}
      >
        <span className="lookPicture">
          <img
            src={src!}
            alt={look.title}
            onError={() => setBrokenImages((prev) => ({ ...prev, [key]: true }))}
          />
        </span>
      </button>
    );
  };

  const renderLaunchItemRows = (items: ItemCard[], look: LookCard | null) => {
    if (items.length === 0) return null;
    return (
      <div className="rows" data-layout="v0.1-rows">
        {items.map((item, idx) => {
          const priceText = getItemDisplayPrice(item);
          const link = getItemDisplayLink(item);
          const roleTag = getRoleTag(item.role);
          return (
            <button
              key={item.id}
              type="button"
              className="row"
              data-item-slot={idx}
              onClick={(e) => onOpenItemDetail(item, look, e.currentTarget)}
            >
              <span className="cat">{item.category}</span>
              <span className="name">
                <span className="nameText">{item.name}</span>
                {roleTag && <span className="roleTag">{roleTag}</span>}
              </span>
              <span className="price">{priceText}</span>
              <span className="kind">{link.label}</span>
              <IconChevronRight />
            </button>
          );
        })}
      </div>
    );
  };

  const renderFullItemGrid = (items: ItemCard[], look: LookCard | null) => {
    const countClass =
      items.length === 1
        ? ' count-1'
        : items.length === 2
          ? ' count-2'
          : '';
    return (
      <div className={`items${countClass}`} data-layout="full-grid">
        {items.map((item, idx) => {
          const src = item.image?.w480 || item.image?.w1200 || '';
          const key = `item-${item.id}`;
          const broken = brokenImages[key];
          return (
            <button
              key={item.id}
              type="button"
              className="piece"
              data-item-slot={idx}
              onClick={(e) => onOpenItemDetail(item, look, e.currentTarget)}
            >
              <span className="itemPicture">
                {src && !broken ? (
                  <img
                    src={src}
                    alt={item.name}
                    onError={() =>
                      setBrokenImages((prev) => ({ ...prev, [key]: true }))
                    }
                  />
                ) : (
                  <span className="imagePlaceholder">单品图待补</span>
                )}
              </span>
              <span className="labelRow">
                <span>{item.name}</span>
                <IconChevronRight />
              </span>
            </button>
          );
        })}
      </div>
    );
  };

  if (!hasCardsSection) {
    return (
      <article data-turn-id={turn.localId}>
        <div className="intro plainTurn">
          {renderRequestHeading()}
          {renderBodyContent()}
        </div>
        {renderVoteControls()}
      </article>
    );
  }

  return (
    <article data-turn-id={turn.localId}>
      <div
        ref={resultRef}
        className={`result${fullLayout ? ' full' : ' launch'}`}
        data-layout-mode={fullLayout ? 'full' : 'v0.1'}
        onKeyDown={handleKeyDown}
        onPointerDown={handlePointerDown}
        onPointerUp={handlePointerUp}
      >
        {isLongRequest && renderRequestHeading()}

        <div className="intro">
          {!isLongRequest && renderRequestHeading()}
          {renderBodyContent()}
        </div>

        {fullLayout ? (
          renderFullItemGrid(lookItems, activeLook)
        ) : (
          <>
            {activeLook && renderLookImage(activeLook)}
            {renderLaunchItemRows(lookItems, activeLook)}
          </>
        )}

        {standaloneItems.length > 0 && (
          <div className="standaloneItems">
            <h3 className="standaloneTitle">相关单品</h3>
            {renderLaunchItemRows(standaloneItems, null)}
          </div>
        )}

        <div className="options">
          {renderVoteControls()}
          {looks.length > 1 && (
            <nav aria-label="切换搭配">
              <button
                type="button"
                aria-label="上一套"
                onClick={() => stepLook(-1)}
              >
                <IconChevronLeft />
              </button>
              <span aria-live="polite">
                {safeLookIndex + 1}/{looks.length}
              </span>
              <button
                type="button"
                aria-label="下一套"
                onClick={() => stepLook(1)}
              >
                <IconChevronRight />
              </button>
            </nav>
          )}
        </div>
      </div>
    </article>
  );
}

export function ReadingView({
  visible,
  turns,
  isStreaming,
  isSubmitting = false,
  followDraft,
  followImage,
  followWarning,
  onFollowDraftChange,
  onFollowImageChange,
  onFollowWarning,
  onSubmitFollowUp,
  onReturnToEdit,
  onChangeLookIndex,
  onOpenItemDetail,
  onOpenLightbox,
  onVote,
  onRetryTurn,
  onEditFailedTurn,
  resetButtonRef,
  followInputRef,
}: ReadingViewProps) {
  const threadRef = useRef<HTMLDivElement>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const scrolledCardsTurnRef = useRef<string | null>(null);

  const lastTurn = turns[turns.length - 1];
  const lastTurnId = lastTurn?.localId ?? null;
  const hasLastTurnCards = Boolean(
    lastTurn?.cards &&
      (lastTurn.cards.looks.length > 0 || lastTurn.cards.items.length > 0),
  );

  const scrollTurnIntoView = (turnId: string) => {
    const thread = threadRef.current;
    if (!thread) return;
    const article = thread.querySelector<HTMLElement>(
      `article[data-turn-id="${turnId}"]`,
    );
    if (!article) return;
    // 按与 #thread 的相对位置计算；offsetTop 相对的是外层 #receipt，会多算 #thread 自身的偏移
    const offset =
      article.getBoundingClientRect().top - thread.getBoundingClientRect().top;
    thread.scrollTop = Math.max(0, thread.scrollTop + offset - 24);
  };

  useEffect(() => {
    if (!visible || !lastTurnId) return;
    scrollTurnIntoView(lastTurnId);
  }, [visible, lastTurnId]);

  useEffect(() => {
    if (!hasLastTurnCards && scrolledCardsTurnRef.current === lastTurnId) {
      scrolledCardsTurnRef.current = null;
    }
  }, [lastTurnId, hasLastTurnCards]);

  useEffect(() => {
    if (!visible || !lastTurnId || !hasLastTurnCards) return;
    if (scrolledCardsTurnRef.current === lastTurnId) return;
    scrolledCardsTurnRef.current = lastTurnId;
    scrollTurnIntoView(lastTurnId);
  }, [visible, lastTurnId, hasLastTurnCards]);

  const handleFileChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    const result = await validateImageFile(file);
    if (!result.ok) {
      onFollowWarning(result.error);
      return;
    }
    onFollowWarning(null);
    onFollowImageChange({ file, previewUrl: result.url });
  };

  const handleRemoveFollowImage = () => {
    onFollowImageChange(null);
  };

  const isBusy = isStreaming || isSubmitting;
  const followLimit = getDraftLimitState(followDraft);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (isBusy) return;
    if (followLimit.isOver) {
      onFollowWarning(`需求请控制在 ${MAX_DRAFT_LENGTH} 字以内。`);
      followInputRef?.current?.focus();
      return;
    }
    if (!followDraft.trim() && !followImage) {
      onFollowWarning('请写下想调整的地方，或上传一张参考图');
      followInputRef?.current?.focus();
      return;
    }
    onFollowWarning(null);
    onSubmitFollowUp();
  };

  return (
    <section
      id="receipt"
      aria-label="穿搭建议"
      hidden={!visible}
    >
      <header>
        <button
          ref={resetButtonRef}
          id="reset"
          type="button"
          onClick={onReturnToEdit}
        >
          <IconBack />
          <span>返回编辑</span>
        </button>
      </header>

      <div
        ref={threadRef}
        id="thread"
        tabIndex={0}
      >
        {turns.map((turn, idx) => (
          <TurnArticle
            key={turn.localId}
            turn={turn}
            isStreaming={isBusy}
            canRetry={idx === turns.length - 1}
            onChangeLookIndex={onChangeLookIndex}
            onOpenItemDetail={onOpenItemDetail}
            onOpenLightbox={onOpenLightbox}
            onVote={onVote}
            onRetryTurn={onRetryTurn}
            onEditFailedTurn={onEditFailedTurn}
          />
        ))}
      </div>

      <footer>
        <div className="followMeta">
          {visible && isSubmitting && (
            <span className="sendingHint" role="status" aria-live="polite">
              正在发送…
            </span>
          )}
          {!isSubmitting && followWarning && (
            <span id="warning" role="alert">
              {followWarning}
            </span>
          )}
          {followLimit.showCounter && (
            <span
              className={`charCount${followLimit.isOver ? ' over' : ''}`}
              aria-live="polite"
            >
              {followLimit.label}
            </span>
          )}
        </div>
        <form id="follow" onSubmit={handleSubmit}>
          <input
            ref={fileInputRef}
            type="file"
            accept="image/jpeg,image/png,image/webp"
            hidden
            onChange={handleFileChange}
          />
          <button
            type="button"
            aria-label="添加参考图"
            disabled={isBusy}
            onClick={() => fileInputRef.current?.click()}
          >
            <IconPlus />
          </button>

          {followImage && (
            <button
              type="button"
              className="followThumb"
              aria-label="移除参考图"
              title="移除参考图"
              disabled={isBusy}
              onClick={handleRemoveFollowImage}
            >
              <img src={followImage.previewUrl} alt="" />
              <IconClose />
            </button>
          )}

          <input
            ref={followInputRef}
            id="question"
            type="text"
            value={followDraft}
            disabled={isBusy}
            aria-invalid={followLimit.isOver || undefined}
            placeholder={
              isBusy
                ? '正在生成回答…'
                : followImage
                  ? '想怎么搭配这张图？'
                  : '想调整哪里？'
            }
            onChange={(e) => {
              onFollowDraftChange(e.target.value);
              if (followWarning) onFollowWarning(null);
            }}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.nativeEvent.isComposing && followLimit.isOver) {
                e.preventDefault();
                onFollowWarning(`需求请控制在 ${MAX_DRAFT_LENGTH} 字以内。`);
              }
            }}
          />
          <button
            id="ask"
            type="submit"
            aria-label="发送追问"
            disabled={isBusy || followLimit.isOver}
          >
            <IconArrowUp />
          </button>
        </form>
      </footer>
    </section>
  );
}
