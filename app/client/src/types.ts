export interface ImageAsset {
  w480: string;
  w1200: string;
  alt?: string;
  from_look?: string;
}

export interface Entrance {
  id: string;
  title: string;
  subtitle: string;
  look_id: string;
  image: ImageAsset | null;
  prompt: string;
  chips: Record<string, string>;
}

export interface LookCard {
  id: string;
  title: string;
  image: ImageAsset | null;
  source_page_url: string | null;
  temp_mark?: string;
  item_ids: string[];
  styling_note?: string | null;
}

export type ItemRole = 'item' | 'alt' | 'anchor';
export type LinkKind = 'product' | 'look_page' | string | null;

export interface ItemCard {
  id: string;
  role: ItemRole;
  category: string;
  name: string;
  brand: string | null;
  price_amount: string | null;
  price_currency: string | null;
  price_label: string | null;
  product_url: string | null;
  link_kind: LinkKind;
  link_label: string | null;
  image: ImageAsset | null;
}

export interface CardsPayload {
  looks: LookCard[];
  items: ItemCard[];
  gaps: string[];
}

export type ChatStage = 'understanding' | 'matching' | 'checking' | 'writing';

export type VoteValue = 'up' | 'down';

export type SseEvent =
  | { type: 'meta'; data: { conversation_id: string; message_id: string } }
  | { type: 'status'; data: { stage: ChatStage | string } }
  | { type: 'delta'; data: { text: string } }
  | { type: 'cards'; data: CardsPayload }
  | { type: 'done'; data: { message_id: string } }
  | { type: 'error'; data: { message: string } };

export interface UploadedImage {
  file: File;
  previewUrl: string;
}

export interface ChatTurn {
  localId: string;
  messageId: string | null;
  userText: string;
  userImageUrl: string | null;
  userImageFile: File | null;
  answerText: string;
  stage: ChatStage | string | null;
  cards: CardsPayload | null;
  activeLookIndex: number;
  status: 'streaming' | 'done' | 'error';
  errorMessage: string | null;
  vote: VoteValue | null;
  votePending: boolean;
  voteError: string | null;
  firstDeltaVisibleAt: number | null;
}
