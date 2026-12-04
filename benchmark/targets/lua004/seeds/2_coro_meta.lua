local mt = { __add = function(a, b) return { v = a.v + b.v } end }
local x = setmetatable({ v = 10 }, mt) + setmetatable({ v = 20 }, mt)
local function tail_sum(k, a) if k <= 0 then return a end return tail_sum(k - 1, a + k) end
local co = coroutine.create(function(n)
  local h = 0
  if n < 0 then debug.sethook(function() h = h + 1 end, "r") end
  for i = 1, n do coroutine.yield(i * 2) end
  return tail_sum(3, h + x.v)
end)
local _, r = coroutine.resume(co, 3)
