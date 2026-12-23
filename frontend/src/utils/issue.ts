/** 展示用问题编号：去掉 BUG- / PRD- 前缀（类型已由旁边的标签表达，避免「Bug BUG-ZT…」重复）。 */
export const issueNoText = (value: unknown) => String(value || '').replace(/^(?:BUG|PRD)-/i, '')
