'use client';
import { usePathname } from 'next/navigation';
import { useEffect } from 'react';
import { GenieButton, GeniePanel } from '@/components/chat/genie-panel';
import { ShopDialogs } from '@/components/shop/dialogs';
import { CartBar } from '@/components/shell/cart-bar';
import { FullPageLoader, useRequireProfile } from '@/components/shell/guard';
import { OrderWatcher } from '@/components/shell/order-watcher';
import { BottomNav, TopBar } from '@/components/shell/top-bar';
import { takeDish } from '@/lib/return-to';
import { useCart } from '@/lib/store/cart';
import { useChat } from '@/lib/store/chat';
import { useFavouriteDishes, useFavourites } from '@/lib/store/favourites';
import { useGenie } from '@/lib/store/genie';
import { useShop } from '@/lib/store/shop';
import { useStorefront } from '@/lib/store/storefront';

export default function AppLayout({ children }: { children: React.ReactNode }) {
  const profile = useRequireProfile();
  const loadChat = useChat((s) => s.load);
  const loadShops = useStorefront((s) => s.load);
  const shopsError = useStorefront((s) => s.error);
  const covered = useGenie((s) => s.sheet);
  const userId = profile?.user_id;
  const path = usePathname();

  useEffect(() => {
    if (profile) void loadShops(profile);
  }, [profile, loadShops]);

  useEffect(() => {
    if (!profile) return;
    const freshen = () => { if (document.visibilityState === 'visible') void useStorefront.getState().freshen(profile); };
    freshen();
    document.addEventListener('visibilitychange', freshen);
    return () => document.removeEventListener('visibilitychange', freshen);
  }, [profile, path]);

  useEffect(() => {
    if (!userId) return;
    loadChat(userId);
    void useFavourites.getState().load();
    void useFavouriteDishes.getState().load();
    void useCart.getState().refresh().then(() => {
      const dish = takeDish();
      if (dish) void useShop.getState().add(dish);
    });
  }, [userId, loadChat]);

  if (!profile) return <FullPageLoader />;
  return (
    <>
      <OrderWatcher userId={profile.user_id} />
      {/* Pages size themselves to this box, not to the window. */}
      <div inert={covered} className="@container min-h-dvh">
        <TopBar profile={profile} />
        <main>
          {shopsError && (
            <p role="alert" className="flex items-center gap-3 px-4 pt-4 md:px-12">
              {shopsError} <button className="btn btn-line btn-sm" onClick={() => void loadShops(profile)}>Try again</button>
            </p>
          )}
          {children}
        </main>
      </div>
      <div inert={covered} className="contents">
        <CartBar />
        <BottomNav />
        <GenieButton />
      </div>
      <GeniePanel profile={profile} />
      <ShopDialogs />
    </>
  );
}
