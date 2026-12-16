import {
  IconCompose,
  IconGrid,
  IconOrbit,
  IconPanelToggle,
  IconScenes,
} from './Icons';

export type StageViewMode = 'space' | 'grid';

interface SidebarProps {
  expanded: boolean;
  onToggleExpand: () => void;
  viewMode: StageViewMode;
  inReading: boolean;
  disabled: boolean;
  onCompose: () => void;
  onSelectView: (mode: StageViewMode) => void;
  onOpenScenes: () => void;
}

export function Sidebar({
  expanded,
  onToggleExpand,
  viewMode,
  inReading,
  disabled,
  onCompose,
  onSelectView,
  onOpenScenes,
}: SidebarProps) {
  return (
    <nav
      id="rail"
      className={expanded ? 'expanded' : undefined}
      aria-label="主导航"
      aria-disabled={disabled || undefined}
    >
      <button
        id="expand"
        type="button"
        aria-expanded={expanded}
        aria-label={expanded ? '收起侧栏' : '展开侧栏'}
        onClick={onToggleExpand}
        disabled={disabled}
      >
        <IconPanelToggle />
        <span>收起侧栏</span>
      </button>

      <button
        id="compose"
        type="button"
        aria-label="编辑需求"
        onClick={onCompose}
        disabled={disabled}
      >
        <IconCompose />
        <span>编辑需求</span>
      </button>

      <button
        id="space"
        type="button"
        data-view="space"
        aria-label="漂浮探索"
        aria-pressed={!inReading && viewMode === 'space'}
        onClick={() => onSelectView('space')}
        disabled={disabled}
      >
        <IconOrbit />
        <span>漂浮探索</span>
      </button>

      <button
        id="overview"
        type="button"
        data-view="grid"
        aria-label="场景一览"
        aria-pressed={!inReading && viewMode === 'grid'}
        onClick={() => onSelectView('grid')}
        disabled={disabled}
      >
        <IconGrid />
        <span>场景一览</span>
      </button>

      <button
        id="openScenes"
        type="button"
        aria-label="风格与场景"
        onClick={onOpenScenes}
        disabled={disabled}
      >
        <IconScenes />
        <span>风格与场景</span>
      </button>
    </nav>
  );
}
