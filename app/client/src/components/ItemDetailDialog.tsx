import { useEffect, useRef, useState } from 'react';
import {
  getItemDisplayLink,
  getItemDisplayPrice,
  getRoleTag,
  getSafeHttpUrl,
} from '../lib/format';
import type { ImageAsset, ItemCard, LookCard } from '../types';
import { IconClose, IconExternal } from './Icons';

interface ItemDetailDialogProps {
  item: ItemCard | null;
  look: LookCard | null;
  onClose: () => void;
  onOpenLightbox: (image: ImageAsset, title: string) => void;
}

export function ItemDetailDialog({
  item,
  look,
  onClose,
  onOpenLightbox,
}: ItemDetailDialogProps) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const [imageBroken, setImageBroken] = useState(false);

  useEffect(() => {
    setImageBroken(false);
  }, [item?.id, item?.image?.w1200, item?.image?.w480]);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (item && !dialog.open) {
      if (typeof dialog.showModal === 'function') {
        dialog.showModal();
      } else {
        dialog.setAttribute('open', '');
      }
    } else if (!item && dialog.open) {
      if (typeof dialog.close === 'function') {
        dialog.close();
      } else {
        dialog.removeAttribute('open');
      }
    }
  }, [item]);

  if (!item) {
    return <dialog ref={dialogRef} id="product" aria-label="单品详情" />;
  }

  const priceText = getItemDisplayPrice(item);
  const link = getItemDisplayLink(item);
  const roleTag = getRoleTag(item.role);
  const imageSrc = item.image?.w1200 || item.image?.w480 || null;
  const isFromLook = Boolean(item.image?.from_look);
  const showImage = Boolean(imageSrc && !imageBroken);

  const sourceUrl = getSafeHttpUrl(look?.source_page_url);
  const showSourceLink = Boolean(sourceUrl && sourceUrl !== link.url);
  const canOpenWholeLook = Boolean(!isFromLook && look?.image && (look.image.w1200 || look.image.w480));

  return (
    <dialog
      ref={dialogRef}
      id="product"
      aria-labelledby="productTitle"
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
      <button
        type="button"
        className="round productClose"
        aria-label="关闭单品详情"
        onClick={onClose}
      >
        <IconClose />
      </button>

      <div className="productMedia">
        <div className={`itemPicture${isFromLook ? ' whole' : ''}`}>
          {showImage ? (
            <img
              src={imageSrc!}
              alt={item.name}
              onError={() => setImageBroken(true)}
            />
          ) : (
            <span className="imagePlaceholder">单品图待补</span>
          )}
        </div>
        {isFromLook && showImage && (
          <small className="mediaCaption">搭配原图，单品图待补</small>
        )}
      </div>

      <div className="productText">
        <div className="productMeta">
          <span>{item.category}</span>
          {item.brand?.trim() && <span> · {item.brand.trim()}</span>}
          {roleTag && <span className="roleBadge">{roleTag}</span>}
        </div>
        <h2 id="productTitle">{item.name}</h2>

        <p id="price">{priceText}</p>

        <div id="destination">
          {link.url ? (
            <a
              href={link.url}
              target="_blank"
              rel="noopener noreferrer"
            >
              <span>
                <strong>{link.label}</strong>
                {link.host && <small>{link.host}</small>}
              </span>
              <IconExternal />
            </a>
          ) : (
            <span className="linkPending">{link.label}</span>
          )}
        </div>

        {(canOpenWholeLook || showSourceLink) && (
          <div className="origin">
            {canOpenWholeLook && look?.image && (
              <button
                type="button"
                onClick={() => onOpenLightbox(look.image!, look.title)}
              >
                查看整套搭配
              </button>
            )}
            {showSourceLink && sourceUrl && (
              <a
                href={sourceUrl}
                target="_blank"
                rel="noopener noreferrer"
              >
                查看出处
                <IconExternal />
              </a>
            )}
          </div>
        )}
      </div>
    </dialog>
  );
}

interface ImageLightboxProps {
  image: ImageAsset | null;
  title: string;
  onClose: () => void;
}

export function ImageLightbox({ image, title, onClose }: ImageLightboxProps) {
  const dialogRef = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (image && !dialog.open) {
      if (typeof dialog.showModal === 'function') {
        dialog.showModal();
      } else {
        dialog.setAttribute('open', '');
      }
    } else if (!image && dialog.open) {
      if (typeof dialog.close === 'function') {
        dialog.close();
      } else {
        dialog.removeAttribute('open');
      }
    }
  }, [image]);

  const src = image?.w1200 || image?.w480 || '';

  return (
    <dialog
      ref={dialogRef}
      id="viewer"
      aria-label={title ? `${title} 大图` : '搭配大图'}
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
      {image && (
        <>
          <button
            type="button"
            className="round viewerClose"
            aria-label="关闭大图"
            onClick={onClose}
          >
            <IconClose />
          </button>
          <img src={src} alt={title || '搭配原图'} />
        </>
      )}
    </dialog>
  );
}
