using System;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Runtime.Loader;

class ReflectTest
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
                Console.WriteLine("OK " + typeName);
                foreach (string pn in new[] { "Id", "Rarity", "Type", "MultiplayerConstraint", "CanonicalEnergyCost", "Title" })
                {
                    var p = t.GetProperty(pn, BindingFlags.Public | BindingFlags.Instance | BindingFlags.FlattenHierarchy);
                    if (p == null) continue;
                    try { Console.WriteLine("  " + pn + "=" + p.GetValue(o, null)); }
                    catch (Exception e) { Console.WriteLine("  " + pn + " ERR " + (e.InnerException ?? e).GetType().Name + ": " + (e.InnerException ?? e).Message); }
                }
            }
            catch (Exception e)
            {
                Console.WriteLine("FAIL " + typeName + ": " + (e.InnerException ?? e).GetType().Name + ": " + (e.InnerException ?? e).Message);
                Console.WriteLine(e.StackTrace);
            }
        }
    }
}
