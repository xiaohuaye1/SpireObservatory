using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Runtime.Loader;

class PoolTest
{
    static void Main(string[] args)
    {
        string gameDll = Path.GetFullPath(args[0]);
        string gameDir = Path.GetDirectoryName(gameDll);
        AssemblyLoadContext.Default.Resolving += (ctx, name) =>
        {
            string p = Path.Combine(gameDir, name.Name + ".dll");
            if (File.Exists(p)) return ctx.LoadFromAssemblyPath(p);
            return null;
        };
        var asm = AssemblyLoadContext.Default.LoadFromAssemblyPath(gameDll);
        foreach (string typeName in args[1].Split(','))
        {
            try
            {
                var t = asm.GetType(typeName);
                if (t == null) { Console.WriteLine("TYPE NOT FOUND " + typeName); continue; }
                object o = Activator.CreateInstance(t, true);
                Console.WriteLine("=== " + typeName + " instantiated ===");
                var prop = t.GetProperty("AllCards", BindingFlags.Public | BindingFlags.Instance | BindingFlags.FlattenHierarchy);
                IEnumerable cards = (IEnumerable)prop.GetValue(o, null);
                int n = 0;
                foreach (var c in cards)
                {
                    n++;
                    var id = c.GetType().GetProperty("Id").GetValue(c, null);
                    var rarity = c.GetType().GetProperty("Rarity").GetValue(c, null);
                    var mp = c.GetType().GetProperty("MultiplayerConstraint").GetValue(c, null);
                    var up = c.GetType().GetProperty("IsUpgradable").GetValue(c, null);
                    if (n <= 5) Console.WriteLine("  " + c.GetType().Name + " id=" + id + " rarity=" + rarity + " mp=" + mp + " up=" + up);
                }
                Console.WriteLine("  count=" + n);
            }
            catch (Exception e)
            {
                Console.WriteLine("FAIL " + typeName + ": " + (e.InnerException ?? e).GetType().Name + ": " + (e.InnerException ?? e).Message);
                Console.WriteLine(e.StackTrace);
            }
        }
    }
}
