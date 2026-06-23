import sys
import os
import time
import json
from flask import Flask, request, jsonify

try:
    import MetaTrader5 as mt5
except ImportError:
    print("------------------------------------------------------------------")
    print("สህተት (Error): The 'MetaTrader5' library is not installed.")
    print("Please install it by running the following command in your terminal/CMD:")
    print("  pip install MetaTrader5 Flask")
    print("------------------------------------------------------------------")
    sys.exit(1)

# Check operating system (MetaTrader5 operates on Windows only)
if os.name != "nt":
    print("------------------------------------------------------------------")
    print("WARNING: MetaTrader5 is only supported natively on Windows.")
    print("Make sure you are running this python script on your Windows PC.")
    print("------------------------------------------------------------------")

app = Flask(__name__)

# Authentication Token is optionally checked. If you configure a security
# token in the EA Settings section of your dashboard, replace it here:
AUTH_TOKEN = ""

def check_auth():
    if not AUTH_TOKEN:
        return True
    auth_header = request.headers.get("Authorization", "")
    return auth_header == AUTH_TOKEN

@app.route('/info', methods=['GET'])
@app.route('/balance', methods=['GET'])
@app.route('/account', methods=['GET'])
def get_info():
    try:
        if not check_auth():
            return jsonify({"error": "Unauthorized: Invalid or missing token"}), 401
        
        if not mt5.initialize():
            return jsonify({"error": f"Failed to initialize MT5 client: {mt5.last_error()}"}), 500
            
        acc_info = mt5.account_info()
        if acc_info is None:
            return jsonify({"error": f"Failed to fetch MT5 account info. Is the terminal open and logged in? Error: {mt5.last_error()}"}), 500
            
        return jsonify({
            "login": str(acc_info.login),
            "broker": acc_info.company,
            "server": acc_info.server,
            "currency": acc_info.currency,
            "balance": acc_info.balance,
            "equity": acc_info.equity,
            "margin": acc_info.margin,
            "freeMargin": acc_info.margin_free,
            "marginLevel": acc_info.margin_level,
            "leverage": acc_info.leverage,
            "name": acc_info.name
        })
    except Exception as e:
        return jsonify({"error": f"Internal Python Bridge Exception in get_info: {str(e)}"}), 500

@app.route('/positions', methods=['GET'])
@app.route('/api/positions', methods=['GET'])
def get_positions():
    try:
        if not check_auth():
            return jsonify({"error": "Unauthorized"}), 401
            
        if not mt5.initialize():
            return jsonify({"error": f"Failed to initialize MT5: {mt5.last_error()}"}), 500
            
        positions = mt5.positions_get()
        if positions is None:
            return jsonify([])
            
        pos_list = []
        for p in positions:
            pos_list.append({
                "id": p.ticket,
                "ticket": str(p.ticket),
                "symbol": p.symbol,
                "type": 0 if p.type == mt5.POSITION_TYPE_BUY else 1,
                "actionType": "ORDER_TYPE_BUY" if p.type == mt5.POSITION_TYPE_BUY else "ORDER_TYPE_SELL",
                "volume": p.volume,
                "openPrice": p.price_open,
                "stoploss": p.sl,
                "takeprofit": p.tp,
                "profit": p.profit,
                "time": str(p.time)
            })
        return jsonify(pos_list)
    except Exception as e:
        return jsonify({"error": f"Internal Python Bridge Exception in get_positions: {str(e)}"}), 500

@app.route('/trade', methods=['POST'])
@app.route('/api/trade', methods=['POST'])
def execute_trade():
    try:
        if not check_auth():
            return jsonify({"error": "Unauthorized"}), 401
            
        if not mt5.initialize():
            return jsonify({"error": f"Failed to initialize MT5: {mt5.last_error()}"}), 500
            
        data = request.json or {}
        action_type = data.get("actionType")
        
        if action_type in ["ORDER_TYPE_BUY", "ORDER_TYPE_SELL"]:
            symbol = data.get("symbol", "XAUUSD")
            volume = float(data.get("volume", 0.1))
            sl = float(data.get("stoploss", 0.0))
            tp = float(data.get("takeprofit", 0.0))
            comment = data.get("comment", "ENQO AI Trade Sync")
            
            symbol_info = mt5.symbol_info(symbol)
            if symbol_info is None:
                return jsonify({"error": f"Symbol {symbol} not found on your MT5 server. Ensure the symbol is active in your Market Watch."}), 400
                
            is_buy = action_type == "ORDER_TYPE_BUY"
            price = symbol_info.ask if is_buy else symbol_info.bid
            order_type = mt5.ORDER_TYPE_BUY if is_buy else mt5.ORDER_TYPE_SELL
            
            request_dict = {
                "action": mt5.TRADE_ACTION_DEAL,
                "symbol": symbol,
                "volume": volume,
                "type": order_type,
                "price": price,
                "deviation": 20,
                "comment": comment,
                "type_time": mt5.ORDER_TIME_GTC,
                "type_filling": mt5.ORDER_FILLING_IOC
            }
            
            if sl > 0:
                request_dict["sl"] = sl
            if tp > 0:
                request_dict["tp"] = tp
                
            result = mt5.order_send(request_dict)
            if result is None:
                return jsonify({
                    "error": f"Order execution failed: mt5.order_send returned None. MT5 Terminal is possibly closed, offline or has failed to accept the request. Error code: {mt5.last_error()}",
                    "description": "Please ensure your MT5 terminal is fully running, logged into an active trade account, and Algo Trading is enabled."
                }), 400
                
            if result.retcode != mt5.TRADE_RETCODE_DONE:
                return jsonify({
                    "error": f"Order execution failed by broker: {result.comment} (code: {result.retcode})",
                    "description": f"Broker code: {result.retcode}. Is Algo trading allowed in MT5 toolbar?"
                }), 400
                
            return jsonify({"success": True, "ticket": result.order, "price": result.price})
            
        elif action_type == "POSITION_CLOSE_ID":
            position_id = int(data.get("id", 0))
            position = mt5.positions_get(ticket=position_id)
            if not position or len(position) == 0:
                return jsonify({"error": f"Position with ticket {position_id} not found"}), 404
                
            pos = position[0]
            symbol = pos.symbol
            volume = pos.volume
            order_type = mt5.ORDER_TYPE_SELL if pos.type == mt5.POSITION_TYPE_BUY else mt5.ORDER_TYPE_BUY
            
            symbol_info = mt5.symbol_info(symbol)
            if symbol_info is None:
                return jsonify({"error": f"Symbol {symbol} for position {position_id} not found on your MT5 server"}), 400
                
            price = symbol_info.bid if pos.type == mt5.POSITION_TYPE_BUY else symbol_info.ask
            
            request_dict = {
                "action": mt5.TRADE_ACTION_DEAL,
                "symbol": symbol,
                "volume": volume,
                "type": order_type,
                "position": position_id,
                "price": price,
                "deviation": 20,
                "comment": "ENQO Close Sync",
                "type_time": mt5.ORDER_TIME_GTC,
                "type_filling": mt5.ORDER_FILLING_IOC
            }
            
            result = mt5.order_send(request_dict)
            if result is None:
                return jsonify({"error": f"Position close failed: mt5.order_send returned None. MT5 Error: {mt5.last_error()}"}), 400
                
            if result.retcode != mt5.TRADE_RETCODE_DONE:
                return jsonify({"error": f"Position close failed: {result.comment} (code: {result.retcode})"}), 400
                
            return jsonify({"success": True, "ticket": result.order})
            
        elif action_type == "POSITION_PARTIAL":
            position_id = int(data.get("id", 0))
            volume = float(data.get("volume", 0.05))
            position = mt5.positions_get(ticket=position_id)
            if not position or len(position) == 0:
                return jsonify({"error": f"Position with ticket {position_id} not found"}), 404
                
            pos = position[0]
            if volume > pos.volume:
                volume = pos.volume
                
            symbol = pos.symbol
            order_type = mt5.ORDER_TYPE_SELL if pos.type == mt5.POSITION_TYPE_BUY else mt5.ORDER_TYPE_BUY
            
            symbol_info = mt5.symbol_info(symbol)
            if symbol_info is None:
                return jsonify({"error": f"Symbol {symbol} for position {position_id} not found"}), 400
                
            price = symbol_info.bid if pos.type == mt5.POSITION_TYPE_BUY else symbol_info.ask
            
            request_dict = {
                "action": mt5.TRADE_ACTION_DEAL,
                "symbol": symbol,
                "volume": volume,
                "type": order_type,
                "position": position_id,
                "price": price,
                "deviation": 20,
                "comment": "ENQO Partial Close Sync",
                "type_time": mt5.ORDER_TIME_GTC,
                "type_filling": mt5.ORDER_FILLING_IOC
            }
            
            result = mt5.order_send(request_dict)
            if result is None:
                return jsonify({"error": f"Partial close failed: mt5.order_send returned None. MT5 Error: {mt5.last_error()}"}), 400
                
            if result.retcode != mt5.TRADE_RETCODE_DONE:
                return jsonify({"error": f"Partial close failed: {result.comment} (code: {result.retcode})"}), 400
                
            return jsonify({"success": True, "ticket": result.order})
            
        return jsonify({"error": f"Unsupported trade actionType: {action_type}"}), 400
    except Exception as e:
        return jsonify({"error": f"Unexpected error in python bridge trade route: {str(e)}"}), 500

if __name__ == '__main__':
    print("------------------------------------------------------------------")
    print("🚀 ENQO-P-Y-WAVE GOLD BOT — MT5 DESKTOP PYTHON BRIDGE 🚀")
    print("------------------------------------------------------------------")
    print("Connecting to MetaTrader 5 terminal on your computer...")
    
    if not mt5.initialize():
        print(f"❌ Initialization failed: {mt5.last_error()}")
        print("Please ensure your MetaTrader 5 App is open and running on this PC!")
        print("Check if you can see XAUUSD in the Market Watch.")
        print("------------------------------------------------------------------")
        time.sleep(10)
        sys.exit(1)
        
    print("✅ Connected successfully to MetaTrader 5!")
    acc = mt5.account_info()
    if acc:
        print(f"Active Login:   {acc.login}")
        print(f"Broker/Company: {acc.company}")
        print(f"Demo or Real:   {'Demo' if acc.server.find('Demo') != -1 else 'Real/Live'}")
        print(f"Balance:        {acc.balance} {acc.currency}")
        print("------------------------------------------------------------------")
        
    print("Starting API Server on http://127.0.0.1:6542")
    print("💡 INSTRUCTIONS TO EXPOSE YOUR PC TO CLOUD WEB APP:")
    print("1. Download & Install ngrok from: https://ngrok.com")
    print("2. Run the following command in another CMD/Terminal window:")
    print("   ngrok http 127.0.0.1:6542")
    print("3. Copy the secure Forwarding URL (looks like https://xxxx.ngrok-free.app)")
    print("4. Paste that https url into the EA Config settings on the Web App!")
    print("------------------------------------------------------------------")
    
    # Run the server
    app.run(host='0.0.0.0', port=6542, debug=False)
