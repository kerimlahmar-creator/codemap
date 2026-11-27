local ReplicatedStorage = game:GetService("ReplicatedStorage")
local Knit = require(ReplicatedStorage.Packages.Knit)
local ShopService = Knit.CreateService({ Name = "ShopService", Client = {} })

ReplicatedStorage.Remotes.BuyItem.OnServerEvent:Connect(function(player, item) end)
