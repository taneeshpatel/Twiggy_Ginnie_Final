'use client';
import clsx from 'clsx';
import { IconHeart } from '@/components/ui/icons';
import type { DishGroup } from '@/lib/shop';
import { heartId, savedAs, useFavouriteDishes, useFavourites } from '@/lib/store/favourites';

/** A white disc, so the heart stands out on every photo. Red and full means saved. `words` says it next to it. */
function Heart({ on, name, onTap, words, className }: { on: boolean; name: string; onTap: () => void; words?: boolean; className?: string }) {
  return (
    <button
      onClick={onTap}
      aria-label={on ? `Remove ${name} from favourites` : `Save ${name} to favourites`}
      className={clsx('flex h-11 min-w-11 shrink-0 items-center justify-center gap-2 rounded-full bg-card shadow-[0_3px_10px_rgba(36,22,15,.22)] transition-transform active:scale-90', on ? 'text-heat' : 'text-ink hover:text-heat', className)}
    >
      <IconHeart filled={on} size={22} />
      {words && <b className="text-[16px] text-ink">{on ? 'Saved' : 'Save'}</b>}
    </button>
  );
}

export function FavouriteButton({ id, name, words, className }: { id: string; name: string; words?: boolean; className?: string }) {
  const { ids, toggle } = useFavourites();
  return <Heart on={ids.includes(id)} name={name} onTap={() => void toggle(id, name)} words={words} className={className} />;
}

export function FavouriteDishButton({ group, className }: { group: DishGroup; className?: string }) {
  const { ids, toggle } = useFavouriteDishes();
  const saved = savedAs(group, ids);
  return <Heart on={!!saved} name={`${group.name} from ${group.restaurant.name}`} onTap={() => void toggle(saved ?? heartId(group), group.name)} className={className} />;
}
