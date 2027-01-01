-- TS 流校验：判断有无 PAT/PMT、视频 PID 是否出 PES 起始、连续性错误
local pat, pmt, vpid = false, false, nil
local pes = false
local packets = 0
local cc_err = 0
local scrambled = false
local lastcc = {}
local cnt = {}

local function pid(b) return (b:byte(2) % 32) * 256 + b:byte(3) end
local function pusi(b) return b:byte(2) >= 64 end
local function afc(b) return math.floor(b:byte(4) / 16) % 4 end
-- 负载起始偏移（1 基），无负载返回 nil
local function payload_off(b)
  local a = afc(b)
  if a == 0 or a == 2 then return nil end
  if a == 3 then return 6 + b:byte(5) end
  return 5
end

while true do
  local b = io.read(188)
  if not b or #b < 188 then break end
  if b:byte(1) ~= 0x47 then break end
  packets = packets + 1
  local p = pid(b)
  if math.floor(b:byte(4) / 64) % 4 ~= 0 then scrambled = true end
  local cc = b:byte(4) % 16
  cnt[p] = (cnt[p] or 0) + 1
  if lastcc[p] and cnt[p] > 300 then
    local d = (cc - lastcc[p]) % 16
    if d ~= 1 and d ~= 0 then cc_err = cc_err + 1 end
  end
  lastcc[p] = cc

  local off = payload_off(b)
  if off and off + 8 < 188 then
    if p == 0 and pusi(b) and not pat then
      local ptr = b:byte(off)
      local s = off + 1 + ptr
      if b:byte(s) == 0x00 then
        pat = true
        local send = s + 3 + ((b:byte(s + 1) % 16) * 256 + b:byte(s + 2)) - 4
        local i = s + 8
        while i + 3 < send do
          local pn = b:byte(i) * 256 + b:byte(i + 1)
          local pp = (b:byte(i + 2) % 32) * 256 + b:byte(i + 3)
          if pn ~= 0 then pmt = pp break end
          i = i + 4
        end
      end
    elseif pmt and p == pmt and pusi(b) and not vpid then
      local ptr = b:byte(off)
      local s = off + 1 + ptr
      if b:byte(s) == 0x02 then
        local pil = (b:byte(s + 10) % 16) * 256 + b:byte(s + 11)
        local es = s + 12 + pil
        local send = s + 3 + ((b:byte(s + 1) % 16) * 256 + b:byte(s + 2)) - 4
        while es + 4 < send do
          local st = b:byte(es)
          local ep = (b:byte(es + 1) % 32) * 256 + b:byte(es + 2)
          local el = (b:byte(es + 3) % 256) * 256 + b:byte(es + 4)
          if st == 0x02 or st == 0x01 or st == 0x1B or st == 0x24 then
            vpid = ep
            break
          end
          es = es + 5 + el
        end
      end
    elseif vpid and p == vpid and pusi(b) and not pes then
      local o = payload_off(b)
      if o and o + 3 < 188 and b:byte(o) == 0 and b:byte(o + 1) == 0 and b:byte(o + 2) == 1 then
        pes = true
      end
    end
  end

  if pes and packets > 1000 then break end
  if packets > 8000 then break end
end

local reason = 'ok'
if packets < 20 then reason = 'nofeed'
elseif not pat then reason = 'nopat'
elseif not pmt then reason = 'nopmt'
elseif scrambled then reason = 'scrambled'
end

local ok = (reason == 'ok') and 1 or 0
print(string.format('%d\t%s\t%d\t%d', ok, reason, packets * 188, cc_err))
