import type { NextConfig } from "next";

const config: NextConfig = {
  agentRules: false,
  devIndicators: false,
  output: process.env.KORTEX_STANDALONE === "1" ? "standalone" : undefined,
};
export default config;
