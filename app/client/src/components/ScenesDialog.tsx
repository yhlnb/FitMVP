import { useEffect, useRef, useState } from 'react';
import type { Entrance } from '../types';
import { IconClose } from './Icons';

interface ScenesDialogProps {
  open: boolean;
  entrances: Entrance[];
  loading: boolean;
  error: string | null;
  onRetry: () => void;
  onSelect: (entrance: Entrance) => void;
  onClose: () => void;
}

export function ScenesDialog({
  open,
  entrances,
  loading,
  error,
  onRetry,
  onSelect,
  onClose,
}: ScenesDialogProps) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const [brokenImages, setBrokenImages] = useState<Record<string, boolean>>({});

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (open && !dialog.open) {
      if (typeof dialog.showModal === 'function') {
        dialog.showModal();
      } else {
        dialog.setAttribute('open', '');
      }
    } else if (!open && dialog.open) {
      if (typeof dialog.close === 'function') {
        dialog.close();
      } else {
        dialog.removeAttribute('open');
      }
    }
  }, [open]);

  return (
    <dialog
      ref={dialogRef}
      id="scenes"
      aria-labelledby="scenesTitle"
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
      onClick={(e) => {
        if (e.target === dialogRef.current) {
          onClose();
        }
      }}
    >
      <div className="dialogHead">
        <div>
          <h2 id="scenesTitle">风格与场景</h2>
          <p className="note">选一个常见场景填入需求，可继续修改后再发送。</p>
        </div>
        <button
          type="button"
          className="round dialogClose"
          aria-label="关闭风格与场景"
          onClick={onClose}
        >
          <IconClose />
        </button>
      </div>

      {loading && <p className="scenesState">正在加载场景入口…</p>}

      {!loading && error && (
        <div className="scenesState" role="alert">
          <p>{error}</p>
          <button type="button" className="retryChip" onClick={onRetry}>
            重试
          </button>
        </div>
      )}

      {!loading && !error && entrances.length === 0 && (
        <p className="scenesState">暂时没有可用场景，可以直接在输入框写下你的需求。</p>
      )}

      {!loading && !error && entrances.length > 0 && (
        <div className="scenesGrid">
          {entrances.map((entry) => {
            const hasImage = Boolean(entry.image?.w480 && !brokenImages[entry.id]);
            return (
              <button
                key={entry.id}
                type="button"
                className="sceneCard"
                onClick={() => onSelect(entry)}
              >
                {hasImage ? (
                  <img
                    src={entry.image!.w480}
                    alt=""
                    onError={() =>
                      setBrokenImages((prev) => ({ ...prev, [entry.id]: true }))
                    }
                  />
                ) : (
                  <div className="sceneCardPlaceholder" aria-hidden="true">
                    <span>{entry.title}</span>
                  </div>
                )}
                <strong>{entry.title}</strong>
                <span>{entry.subtitle}</span>
              </button>
            );
          })}
        </div>
      )}
    </dialog>
  );
}
