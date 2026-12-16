import { useEffect, useRef } from 'react';
import { IconClose } from './Icons';

interface HelpDialogProps {
  open: boolean;
  onClose: () => void;
}

export function HelpDialog({ open, onClose }: HelpDialogProps) {
  const dialogRef = useRef<HTMLDialogElement>(null);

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
      id="info"
      aria-labelledby="helpTitle"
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
        <h2 id="helpTitle">使用说明</h2>
        <button
          type="button"
          className="round dialogClose"
          aria-label="关闭使用说明"
          onClick={onClose}
        >
          <IconClose />
        </button>
      </div>
      <p>
        点击任意场景卡片，或从左侧栏打开「风格与场景」，即可把场景需求填入输入框；也可以直接写下温度、场合、想穿的廓形或颜色，并附上一张参考图（JPG、PNG、WebP，10 MiB 以内）。
      </p>
      <p>
        按回车提交后可查看整套搭配与单品清单，支持在多套方案间切换，点击单品查看价格与链接信息。按 Esc 可关闭弹窗或返回编辑。
      </p>
    </dialog>
  );
}
