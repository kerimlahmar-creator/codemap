using System;
using Game.Core;

namespace Game
{
    public class Player
    {
        public void Hit()
        {
            Health.Damage(10);
        }
    }
}
