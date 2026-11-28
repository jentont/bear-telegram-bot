import { create } from "zustand";
export const useNavigation = create<{ tab: number; go: (tab: number) => void }>(
  (set) => ({ tab: 1, go: (tab) => set({ tab }) }),
);
