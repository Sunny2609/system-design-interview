-- KEYS[1]: state hash; ARGV: integer limit, window ms.
-- Return [allowed, current, previous, estimate as decimal string].
-- Projected estimate policy uses integer cross-multiplication.
local limit, w = tonumber(ARGV[1]), tonumber(ARGV[2])
if not limit or limit < 1 or limit ~= math.floor(limit) or
   not w or w < 1 or w ~= math.floor(w) or limit*w > 1e14 then
  return redis.error_reply("invalid or excessively large policy")
end
local t = redis.call("TIME")
local now = tonumber(t[1]) * 1000 + math.floor(tonumber(t[2]) / 1000)
local id = math.floor(now / w)
local elapsed = now - id*w
local h = redis.call("HMGET", KEYS[1], "id", "current", "previous", "last")
local old, last = tonumber(h[1]), tonumber(h[4])
local c, p = tonumber(h[2]) or 0, tonumber(h[3]) or 0
if last and now < last then return redis.error_reply("clock moved backward") end
if old ~= id then
  p = (old == id-1) and c or 0
  c = 0
end
local numerator = c*w + p*(w-elapsed)
local allowed = 0
if numerator + w <= limit*w then
  c = c+1
  allowed = 1
end
redis.call("HSET", KEYS[1], "id", id, "current", c, "previous", p, "last", now)
redis.call("PEXPIRE", KEYS[1], 2*w)
return {allowed, c, p, string.format("%.6f", (c*w+p*(w-elapsed))/w)}
