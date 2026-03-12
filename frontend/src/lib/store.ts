import { create } from 'zustand';

interface DashboardState {
  killSwitchActive: boolean;
  executionState: string;
  btcPrice: number;
  accountBalance: number;
  position: any;
  setSystemStatus: (status: any) => void;
}

export const useDashboardStore = create<DashboardState>((set) => ({
  killSwitchActive: true, // Default safe mode
  executionState: 'IDLE',
  btcPrice: 0,
  accountBalance: 0,
  position: null,
  setSystemStatus: (status) => set({
    killSwitchActive: status.kill_switch_active,
    executionState: status.execution_state,
    btcPrice: status.btc_price,
    accountBalance: status.account_balance_usdt,
    position: status.position
  })
}));
