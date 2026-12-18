// Rasterize the same logo paths as web/icons.svg for the taskbar and Explorer.
using System;
using System.IO;
using System.Windows;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Xml;

class IconBuilder
{
    [STAThread]
    static void Main(string[] args)
    {
        var svg = new XmlDocument();
        svg.Load(args[0]);
        var paths = svg.SelectNodes("//*[@id='logo']//*[local-name()='path']");
        int[] sizes = {16, 20, 24, 32, 40, 48, 64, 96, 128, 256};
        var body = new MemoryStream();
        using (var output = new BinaryWriter(File.Create(args[1])))
        {
            output.Write((short)0);
            output.Write((short)1);
            output.Write((short)sizes.Length);
            foreach (int size in sizes)
            {
                var drawing = new DrawingVisual();
                using (var dc = drawing.RenderOpen())
                {
                    dc.PushTransform(new ScaleTransform(size / 52.0, size / 52.0));
                    var sky = new LinearGradientBrush(Color.FromRgb(29, 159, 220), Color.FromRgb(4, 41, 89), 75.0);
                    dc.DrawRoundedRectangle(sky, null, new Rect(0, 0, 52, 52), 12, 12);
                    dc.PushTransform(new TranslateTransform(4, 4));
                    foreach (XmlElement path in paths)
                    {
                        bool line = path.ParentNode.Attributes["stroke-width"] != null && path.GetAttribute("stroke") != "none";
                        var shape = Geometry.Parse(path.GetAttribute("d"));
                        dc.DrawGeometry(line ? null : Brushes.White, line ? new Pen(Brushes.LightCyan, 1.4) : null, shape);
                    }
                    dc.Pop();
                    dc.Pop();
                }
                var bitmap = new RenderTargetBitmap(size, size, 96, 96, PixelFormats.Pbgra32);
                bitmap.Render(drawing);
                var png = new PngBitmapEncoder();
                png.Frames.Add(BitmapFrame.Create(bitmap));
                int offset = (int)body.Length;
                using (var stream = new MemoryStream())
                {
                    png.Save(stream);
                    stream.WriteTo(body);
                }
                output.Write((byte)size);
                output.Write((byte)size);
                output.Write((short)0);
                output.Write((short)1);
                output.Write((short)32);
                output.Write((int)body.Length - offset);
                output.Write(6 + 16 * sizes.Length + offset);
            }
            output.Write(body.ToArray());
        }
    }
}
