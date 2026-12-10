/** 按 JSON 内容比较两个值（null 和 undefined 算相同） */
export const sameJson = (a: unknown, b: unknown) => JSON.stringify(a ?? null) === JSON.stringify(b ?? null);
