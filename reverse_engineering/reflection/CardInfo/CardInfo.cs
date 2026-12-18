using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Runtime.Loader;

class CardInfo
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
        var names = new HashSet<string>();
        foreach (string fileName in args.Skip(1))
        {
            foreach (var line in File.ReadAllLines(fileName))
            {
                var s = line.Trim();
                if (s.Length > 0) names.Add(s);
            }
        }
        Console.WriteLine(
            "className\tid\trarity\ttype\tmultiplayer\tupgradable\t" +
            "max_upgrade_level\ttags\tkeywords\tgains_block\tis_removable\t" +
            "tags_up\tkeywords_up\tgains_block_up\tis_removable_up"
        );
        foreach (string n in names)
        {
            try
            {
                var t = asm.GetType("MegaCrit.Sts2.Core.Models.Cards." + n);
                if (t == null) { Console.WriteLine(n + "\tTYPE_NOT_FOUND" + new string('\t', 13)); continue; }
                object o = Activator.CreateInstance(t, true);
                string maxUpgradeText = Get(o, "MaxUpgradeLevel");
                string baseUpgradable = Get(o, "IsUpgradable");
                int maxUpgrade = 0;
                int.TryParse(maxUpgradeText, out maxUpgrade);
                string tags = GetList(o, "Tags");
                string keywords = GetList(o, "Keywords");
                string gainsBlock = Get(o, "GainsBlock");
                string isRemovable = Get(o, "IsRemovable");
                string tagsUp = tags;
                string keywordsUp = keywords;
                string gainsBlockUp = gainsBlock;
                string isRemovableUp = isRemovable;
                if (maxUpgrade > 0)
                {
                    var levelProp = o.GetType().GetProperty(
                        "CurrentUpgradeLevel",
                        BindingFlags.Public | BindingFlags.Instance | BindingFlags.FlattenHierarchy
                    );
                    if (levelProp != null)
                    {
                        try
                        {
                            levelProp.SetValue(o, 1);
                            tagsUp = GetList(o, "Tags");
                            keywordsUp = GetList(o, "Keywords");
                            gainsBlockUp = Get(o, "GainsBlock");
                            isRemovableUp = Get(o, "IsRemovable");
                        }
                        catch
                        {
                            // Keep the base-level values if the helper cannot
                            // mutate a particular card.
                        }
                    }
                }
                Console.WriteLine(string.Join("\t", new[] {
                    n,
                    Get(o, "Id"),
                    Get(o, "Rarity"),
                    Get(o, "Type"),
                    Get(o, "MultiplayerConstraint"),
                    baseUpgradable,
                    maxUpgradeText,
                    tags,
                    keywords,
                    gainsBlock,
                    isRemovable,
                    tagsUp,
                    keywordsUp,
                    gainsBlockUp,
                    isRemovableUp
                }));
            }
            catch (Exception e)
            {
                Console.WriteLine(n + "\tERROR:" + (e.InnerException ?? e).GetType().Name + ":" + (e.InnerException ?? e).Message + new string('\t', 13));
            }
        }
    }

    static string Get(object o, string prop)
    {
        try
        {
            var p = o.GetType().GetProperty(prop, BindingFlags.Public | BindingFlags.Instance | BindingFlags.FlattenHierarchy);
            if (p == null) return "NO_PROP";
            var v = p.GetValue(o, null);
            return v == null ? "null" : v.ToString();
        }
        catch (Exception e)
        {
            return "ERR:" + (e.InnerException ?? e).GetType().Name;
        }
    }

    static string GetList(object o, string prop)
    {
        try
        {
            var p = o.GetType().GetProperty(prop, BindingFlags.Public | BindingFlags.Instance | BindingFlags.FlattenHierarchy);
            if (p == null) return "NO_PROP";
            var v = p.GetValue(o, null) as System.Collections.IEnumerable;
            if (v == null) return "null";
            var names = new List<string>();
            foreach (var item in v)
            {
                names.Add(item == null ? "null" : item.ToString());
            }
            return string.Join("|", names);
        }
        catch (Exception e)
        {
            return "ERR:" + (e.InnerException ?? e).GetType().Name;
        }
    }
}
