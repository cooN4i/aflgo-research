local hits = 0
local function step(n)
  if n <= 0 then return 1 end
  return n + step(n - 1)
end
local function setup_hook(mask)
  if mask == "call_only" then
    debug.sethook(function() hits = hits + 1 end, "c")
  end
end
setup_hook("call_only")
local out = step(5)
debug.sethook()
