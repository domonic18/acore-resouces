import { describe, expect, it } from "vitest";
import {
  LOCAL_LOGIN_PATH,
  isLocalLoginForced,
  parseSsoCallbackHash,
  postLoginPath,
  safeNextPath,
  ssoErrorText,
  ssoLoginUrl,
} from "./sso";

describe("safeNextPath", () => {
  it("接受站内相对路径", () => {
    expect(safeNextPath("/dist")).toBe("/dist");
    expect(safeNextPath("/dist?tab=1#top")).toBe("/dist?tab=1#top");
    expect(safeNextPath(" /resources ")).toBe("/resources");
  });

  it("拒绝开放重定向与非法输入", () => {
    expect(safeNextPath("")).toBe("/");
    expect(safeNextPath(null)).toBe("/");
    expect(safeNextPath("https://evil.example")).toBe("/");
    expect(safeNextPath("//evil.example")).toBe("/");
    expect(safeNextPath("/a\\b")).toBe("/");
    expect(safeNextPath("/a\nb")).toBe("/");
    expect(safeNextPath(`/${"a".repeat(512)}`)).toBe("/");
  });
});

describe("parseSsoCallbackHash", () => {
  it("解析 token 与 next", () => {
    expect(parseSsoCallbackHash("#token=abc.def&next=%2Fdist%3Ftab%3D1")).toEqual({
      token: "abc.def",
      next: "/dist?tab=1",
    });
  });

  it("不带 # 前缀也可解析；非法 next 回退 /", () => {
    expect(parseSsoCallbackHash("token=abc&next=//evil.example")).toEqual({
      token: "abc",
      next: "/",
    });
  });

  it("缺少 token 返回 null", () => {
    expect(parseSsoCallbackHash("")).toBeNull();
    expect(parseSsoCallbackHash("#")).toBeNull();
    expect(parseSsoCallbackHash("#next=%2Fdist")).toBeNull();
    expect(parseSsoCallbackHash("#token=&next=%2F")).toBeNull();
  });
});

describe("isLocalLoginForced", () => {
  it("local=1 或 sso_error 强制本地表单", () => {
    expect(isLocalLoginForced("?local=1")).toBe(true);
    expect(isLocalLoginForced("?local=1&sso_error=state")).toBe(true);
    expect(isLocalLoginForced("?sso_error=code")).toBe(true);
    expect(isLocalLoginForced("")).toBe(false);
    expect(isLocalLoginForced("?local=0")).toBe(false);
  });

  it("LOCAL_LOGIN_PATH 的查询串会强制本地表单", () => {
    expect(isLocalLoginForced(new URL(LOCAL_LOGIN_PATH, "https://x").search)).toBe(true);
  });
});

describe("postLoginPath", () => {
  it("保留普通回跳路径，空值与无权限页回退首页", () => {
    expect(postLoginPath("/dist")).toBe("/dist");
    expect(postLoginPath("/resources?type=mount")).toBe("/resources?type=mount");
    expect(postLoginPath(" /resources ")).toBe("/resources");
    expect(postLoginPath(null)).toBe("/");
    expect(postLoginPath(undefined)).toBe("/");
    expect(postLoginPath("")).toBe("/");
    expect(postLoginPath("/no-access")).toBe("/");
  });
});

describe("ssoErrorText", () => {
  it("映射已知错误码并兜底未知值", () => {
    expect(ssoErrorText(null)).toBe("");
    expect(ssoErrorText("state")).toContain("状态校验");
    expect(ssoErrorText("code")).toContain("授权");
    expect(ssoErrorText("config")).toContain("配置");
    expect(ssoErrorText("other")).toBe("主站登录失败，请重新登录");
  });
});

describe("ssoLoginUrl", () => {
  it("编码 next 并清洗非法值", () => {
    const url = ssoLoginUrl("/dist?tab=1");
    expect(url).toContain("/api/auth/sso/login?next=");
    expect(url).toContain(encodeURIComponent("/dist?tab=1"));
    expect(ssoLoginUrl("//evil.example")).toContain("next=%2F");
  });
});
