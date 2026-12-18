// ESLint 9 flat config。分层规则（boundaries）与 docs/arch/07 §二 对齐：
// lib（纯函数）← shared ← components ← features ← pages ← app。
// 唯一待开启的规则是 components ↛ features（现有 6 个组件引用 feature），P7 收编后开启。
import js from "@eslint/js";
import boundaries from "eslint-plugin-boundaries";
import reactHooks from "eslint-plugin-react-hooks";
import reactRefresh from "eslint-plugin-react-refresh";
import globals from "globals";
import tseslint from "typescript-eslint";

const LIB_PURE_MESSAGE = "lib 是纯函数层：不碰 React / 路由 / Query，需要 hook 放到组件层或 hooks/";

export default tseslint.config(
  {
    ignores: [
      "dist",
      "scripts",
      "vite.config.ts",
      "tailwind.config.ts",
      "postcss.config.js",
      "src/shared/api-schema.d.ts",
    ],
  },
  js.configs.recommended,
  ...tseslint.configs.recommended,
  {
    files: ["**/*.{ts,tsx}"],
    languageOptions: {
      globals: { ...globals.browser },
    },
    linterOptions: {
      reportUnusedDisableDirectives: "error",
    },
    settings: {
      "import/resolver": { typescript: { project: "./tsconfig.json" } },
      "boundaries/elements": [
        { type: "app", pattern: "src/app" },
        { type: "pages", pattern: "src/pages" },
        { type: "components", pattern: "src/components" },
        { type: "shared", pattern: "src/shared" },
        { type: "lib", pattern: "src/lib" },
        { type: "feature-{{name}}", pattern: "src/features/*", capture: ["name"] },
      ],
    },
    plugins: { boundaries },
    rules: {
      "@typescript-eslint/consistent-type-imports": "error",
      "@typescript-eslint/no-explicit-any": "error",
      "boundaries/element-types": [
        "error",
        {
          default: "disallow",
          rules: [
            { from: "app", allow: ["**"], message: "app 是路由壳，可引用任何层" },
            {
              from: "pages",
              allow: ["**"],
              disallow: ["app"],
              message: "pages 不得引用 app（路由壳）；需要鉴权用 features/auth",
            },
            {
              from: "feature-*",
              allow: ["feature-{{name}}", "components", "shared", "lib"],
              disallow: ["app", "pages"],
              message: "feature 只能引用 components / shared / lib",
            },
            // 登录态 / 权限是横切关注点，任何 feature 都可引用 features/auth
            {
              from: "feature-*",
              allow: [["feature-*", { name: "auth" }]],
              message: "auth 是横切层，可被任意 feature 引用",
            },
            // MPQ 查看器复用 DBC 列配置；P7 评估是否下沉到 components
            {
              from: [["feature-*", { name: "mpq" }]],
              allow: [["feature-*", { name: "dbc" }]],
              message: "mpq 复用 dbc 列配置",
            },
            {
              from: "components",
              // P7 收编后删除 "feature-{{name}}"，components 不再认识具体业务
              allow: ["components", "feature-*", "shared", "lib"],
              disallow: ["app", "pages"],
              message: "components 只能引用 components / shared / lib",
            },
            {
              from: "shared",
              allow: ["shared", "lib"],
              message: "shared 是底层：只能引用 shared / lib",
            },
            {
              from: "lib",
              allow: ["lib"],
              message: "lib 是纯函数层：只能引用 lib，不碰 React / 业务层",
            },
          ],
        },
      ],
    },
  },
  reactHooks.configs["recommended-latest"],
  reactRefresh.configs.vite,
  {
    // boundaries 只管项目内层级；npm 包（React 家族）用 no-restricted-imports 挡
    files: ["src/lib/**/*.{ts,tsx}"],
    rules: {
      "no-restricted-imports": [
        "error",
        {
          paths: ["react", "react-dom", "react-router-dom", "@tanstack/react-query"].map(
            (name) => ({ name, message: LIB_PURE_MESSAGE }),
          ),
          patterns: [{ group: ["@react-three/*"], message: LIB_PURE_MESSAGE }],
        },
      ],
    },
  },
);
