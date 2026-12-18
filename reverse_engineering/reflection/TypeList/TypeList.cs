using System;
using System.IO;
using System.Reflection.Metadata;
using System.Reflection.PortableExecutable;

class Program
{
    static void Main(string[] args)
    {
        using (var fs = File.OpenRead(args[0]))
        using (var pe = new PEReader(fs))
        {
            var md = pe.GetMetadataReader();
            Console.WriteLine("Assembly: " + md.GetString(md.GetAssemblyDefinition().Name));
            foreach (var th in md.TypeDefinitions)
            {
                var td = md.GetTypeDefinition(th);
                string ns = md.GetString(td.Namespace);
                string name = md.GetString(td.Name);
                string full = string.IsNullOrEmpty(ns) ? name : ns + "." + name;
                if (args.Length > 1 && full.IndexOf(args[1], StringComparison.OrdinalIgnoreCase) < 0) continue;
                Console.WriteLine(full + "\tmethods=" + td.GetMethods().Count + "\tfields=" + td.GetFields().Count + "\tprops=" + td.GetProperties().Count);
            }
        }
    }
}
