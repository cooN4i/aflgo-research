local function fold(t)
  local s = 0
  for i = 1, #t do s = s + t[i] * 2 end
  return s
end
local ok, tag = pcall(string.format, "v:%d", fold({ 1, 3, 5, 7 }))
local acc = ok and #tag or 0
for i = 1, 12 do acc = acc + (i % 4) end
