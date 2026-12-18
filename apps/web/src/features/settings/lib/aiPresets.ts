export type AiProtocol = "openai" | "anthropic";

export interface PresetVariant {
  protocol: AiProtocol;
  baseUrl: string;
  model: string;
}

export const PRESETS: { label: string; variants: PresetVariant[] }[] = [
  {
    label: "智谱 GLM",
    variants: [
      {
        protocol: "anthropic",
        baseUrl: "https://open.bigmodel.cn/api/anthropic",
        model: "glm-5.3",
      },
      {
        protocol: "openai",
        baseUrl: "https://open.bigmodel.cn/api/paas/v4",
        model: "glm-5.3",
      },
    ],
  },
  {
    label: "Kimi",
    variants: [
      {
        protocol: "anthropic",
        baseUrl: "https://api.moonshot.cn/anthropic",
        model: "kimi-k3",
      },
      {
        protocol: "openai",
        baseUrl: "https://api.moonshot.cn/v1",
        model: "kimi-k3",
      },
    ],
  },
  {
    label: "DeepSeek",
    variants: [
      {
        protocol: "anthropic",
        baseUrl: "https://api.deepseek.com/anthropic",
        model: "deepseek-chat",
      },
      {
        protocol: "openai",
        baseUrl: "https://api.deepseek.com/v1",
        model: "deepseek-chat",
      },
    ],
  },
  {
    label: "MiniMax",
    variants: [
      {
        protocol: "anthropic",
        baseUrl: "https://api.minimaxi.com/anthropic",
        model: "MiniMax-M3",
      },
      {
        protocol: "openai",
        baseUrl: "https://api.minimaxi.com/v1",
        model: "MiniMax-M3",
      },
    ],
  },
  {
    label: "Ollama",
    variants: [
      {
        protocol: "openai",
        baseUrl: "http://localhost:11434/v1",
        model: "qwen3:8b",
      },
    ],
  },
];
