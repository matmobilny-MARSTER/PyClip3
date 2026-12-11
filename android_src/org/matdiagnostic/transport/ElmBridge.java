package org.matdiagnostic.transport;

import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.bluetooth.BluetoothAdapter;
import android.bluetooth.BluetoothDevice;
import android.bluetooth.BluetoothManager;
import android.bluetooth.BluetoothSocket;
import android.hardware.usb.UsbManager;
import android.hardware.usb.UsbDeviceConnection;
import com.hoho.android.usbserial.driver.UsbSerialDriver;
import com.hoho.android.usbserial.driver.UsbSerialPort;
import com.hoho.android.usbserial.driver.UsbSerialProber;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.UUID;
import java.util.Set;

public final class ElmBridge {
    private final Context context;
    private BluetoothSocket socket;
    private UsbSerialPort port;
    private UsbDeviceConnection connection;
    private InputStream input;
    private OutputStream output;
    private static final UUID SPP = UUID.fromString("00001101-0000-1000-8000-00805f9b34fb");
    // Restricted to explicitly supported, non-actuating read-only queries.
    private static final Set<String> ALLOWED = new java.util.HashSet<>(
        java.util.Arrays.asList("ATI","ATRV","ATDP","ATDPN","0100","0104","0105","010C",
                               "010B","010D","010F","0111","03","07","0900","0902","0904"));

    public ElmBridge(Context context) { this.context = context.getApplicationContext(); }

    private BluetoothAdapter adapter() throws IOException {
        BluetoothManager manager = (BluetoothManager) context.getSystemService(Context.BLUETOOTH_SERVICE);
        BluetoothAdapter adapter = manager == null ? null : manager.getAdapter();
        if (adapter == null || !adapter.isEnabled()) throw new IOException("Bluetooth unavailable");
        return adapter;
    }

    private UsbManager usb() throws IOException {
        UsbManager manager = (UsbManager) context.getSystemService(Context.USB_SERVICE);
        if (manager == null) throw new IOException("USB host unavailable");
        return manager;
    }

    public String[] pairedBluetooth() throws IOException {
        ArrayList<String> result = new ArrayList<>();
        for (BluetoothDevice device : adapter().getBondedDevices())
            result.add(device.getAddress() + " | " + device.getName());
        return result.toArray(new String[0]);
    }

    public String[] usbDevices() throws IOException {
        ArrayList<String> result = new ArrayList<>();
        for (UsbSerialDriver driver : UsbSerialProber.getDefaultProber().findAllDrivers(usb()))
            result.add(driver.getDevice().getDeviceId() + " | " + driver.getClass().getSimpleName());
        return result.toArray(new String[0]);
    }

    public synchronized void connectBluetooth(String address) throws IOException {
        close();
        BluetoothAdapter a = adapter();
        BluetoothDevice device = a.getRemoteDevice(address);
        if (device.getBondState() != BluetoothDevice.BOND_BONDED)
            throw new IOException("Device not paired");
        try {
            socket = device.createRfcommSocketToServiceRecord(SPP);
            socket.connect();
            input = socket.getInputStream();
            output = socket.getOutputStream();
        } catch (IOException | RuntimeException e) { close(); throw e; }
    }

    public synchronized void connectUsb(int id, int baud) throws Exception {
        close();
        UsbManager manager = usb();
        UsbSerialDriver selected = null;
        for (UsbSerialDriver d : UsbSerialProber.getDefaultProber().findAllDrivers(manager))
            if (d.getDevice().getDeviceId() == id) { selected = d; break; }
        if (selected == null || selected.getPorts().size() != 1)
            throw new IOException("USB device absent or ambiguous");
        if (!manager.hasPermission(selected.getDevice())) {
            Intent intent = new Intent(context.getPackageName() + ".USB_PERMISSION");
            intent.setPackage(context.getPackageName());
            PendingIntent permission = PendingIntent.getBroadcast(context, id, intent,
                    PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
            manager.requestPermission(selected.getDevice(), permission);
            long deadline = android.os.SystemClock.elapsedRealtime() + 30000;
            while (!manager.hasPermission(selected.getDevice())) {
                if (android.os.SystemClock.elapsedRealtime() >= deadline)
                    throw new IOException("USB permission not granted");
                Thread.sleep(100);
            }
        }
        try {
            connection = manager.openDevice(selected.getDevice());
            if (connection == null) throw new IOException("USB open failed");
            port = selected.getPorts().get(0);
            port.open(connection);
            port.setParameters(baud, 8, UsbSerialPort.STOPBITS_1, UsbSerialPort.PARITY_NONE);
        } catch (IOException | RuntimeException e) { close(); throw e; }
    }

    public synchronized String query(String command) throws Exception {
        if (!ALLOWED.contains(command)) throw new IOException("Unsupported read-only request");
        if (socket == null && port == null) throw new IOException("Not connected");
        byte[] request = (command + "\r").getBytes(StandardCharsets.US_ASCII);
        ByteArrayOutputStream response = new ByteArrayOutputStream();
        long deadline = android.os.SystemClock.elapsedRealtime() + 10000;
        byte[] chunk = new byte[256];
        try {
            if (port != null) port.write(request, 1500);
            else { output.write(request); output.flush(); }
            while (android.os.SystemClock.elapsedRealtime() < deadline) {
                int n;
                if (port != null) n = port.read(chunk, 150);
                else {
                    if (input.available() == 0) { Thread.sleep(15); continue; }
                    n = input.read(chunk, 0, Math.min(chunk.length, input.available()));
                    if (n < 0) throw new IOException("Connection closed");
                }
                for (int i = 0; i < n; i++) {
                    if (chunk[i] == '>') {
                        if (i != n - 1) throw new IOException("Trailing data after prompt");
                        return response.toString("US-ASCII");
                    }
                    if (response.size() >= 8192) throw new IOException("Response too long");
                    response.write(chunk[i]);
                }
            }
            throw new IOException("ELM response timeout");
        } catch (Exception e) { close(); throw e; }
    }

    public String readDocument(String uri) throws IOException {
        try (InputStream stream = context.getContentResolver().openInputStream(android.net.Uri.parse(uri))) {
            if (stream == null) throw new IOException("Document unavailable");
            ByteArrayOutputStream bytes = new ByteArrayOutputStream();
            byte[] buffer = new byte[8192];
            int n;
            while ((n = stream.read(buffer)) != -1) {
                if (bytes.size() + n > 4 * 1024 * 1024) throw new IOException("Definition exceeds 4 MiB");
                bytes.write(buffer, 0, n);
            }
            return android.util.Base64.encodeToString(bytes.toByteArray(), android.util.Base64.NO_WRAP);
        }
    }

    public synchronized void close() {
        try { if (port != null) port.close(); } catch (Exception ignored) {}
        try { if (connection != null) connection.close(); } catch (Exception ignored) {}
        try { if (socket != null) socket.close(); } catch (Exception ignored) {}
        port = null; connection = null; socket = null; input = null; output = null;
    }
}
