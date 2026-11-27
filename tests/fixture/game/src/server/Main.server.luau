local ReplicatedStorage = game:GetService("ReplicatedStorage")
local Util = require(ReplicatedStorage:WaitForChild("Shared"):WaitForChild("Util"))
local function start()
	print(Util.speed())
end
start()
