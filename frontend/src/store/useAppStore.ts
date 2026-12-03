import { create } from 'zustand';
import { createJSONStorage, persist } from 'zustand/middleware';
import type { Property, UserOut } from '../types';

export const MAX_COMPARE_ITEMS = 4;

export interface AppState {
  token: string | null;
  user: UserOut | null;
  compareItems: Property[];
  favoriteIds: string[];

  setAuth: (token: string, user: UserOut) => void;
  setUser: (user: UserOut | null) => void;
  clearAuth: () => void;

  addCompareItem: (property: Property) => boolean;
  removeCompareItem: (propertyId: string) => void;
  toggleCompareItem: (property: Property) => void;
  clearCompare: () => void;

  setFavoriteIds: (ids: string[]) => void;
  addFavoriteId: (propertyId: string) => void;
  removeFavoriteId: (propertyId: string) => void;
  toggleFavoriteId: (propertyId: string) => void;
}

export const useAppStore = create<AppState>()(
  persist(
    (set, get) => ({
      token: null,
      user: null,
      compareItems: [],
      favoriteIds: [],

      setAuth: (token, user) => set({ token, user }),

      setUser: (user) => set({ user }),

      clearAuth: () => set({ token: null, user: null, favoriteIds: [] }),

      addCompareItem: (property) => {
        const current = get().compareItems;
        if (current.some((item) => item.property_id === property.property_id)) {
          return true;
        }
        if (current.length >= MAX_COMPARE_ITEMS) {
          return false;
        }
        set({ compareItems: [...current, property] });
        return true;
      },

      removeCompareItem: (propertyId) =>
        set((state) => ({
          compareItems: state.compareItems.filter((item) => item.property_id !== propertyId),
        })),

      toggleCompareItem: (property) => {
        const current = get().compareItems;
        const exists = current.some((item) => item.property_id === property.property_id);
        if (exists) {
          set({
            compareItems: current.filter((item) => item.property_id !== property.property_id),
          });
          return;
        }
        if (current.length >= MAX_COMPARE_ITEMS) {
          return;
        }
        set({ compareItems: [...current, property] });
      },

      clearCompare: () => set({ compareItems: [] }),

      setFavoriteIds: (ids) => set({ favoriteIds: Array.from(new Set(ids)) }),

      addFavoriteId: (propertyId) =>
        set((state) =>
          state.favoriteIds.includes(propertyId)
            ? state
            : { favoriteIds: [...state.favoriteIds, propertyId] }
        ),

      removeFavoriteId: (propertyId) =>
        set((state) => ({
          favoriteIds: state.favoriteIds.filter((id) => id !== propertyId),
        })),

      toggleFavoriteId: (propertyId) =>
        set((state) => ({
          favoriteIds: state.favoriteIds.includes(propertyId)
            ? state.favoriteIds.filter((id) => id !== propertyId)
            : [...state.favoriteIds, propertyId],
        })),
    }),
    {
      name: 'aqar-ai-app-store',
      storage: createJSONStorage(() => localStorage),
      partialize: (state) => ({
        token: state.token,
        user: state.user,
        compareItems: state.compareItems,
        favoriteIds: state.favoriteIds,
      }),
    }
  )
);
