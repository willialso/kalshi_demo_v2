#!/bin/bash

# Start Kalshi Demo V3 Backend and Frontend Servers

echo "🚀 Starting Kalshi Demo V3 Servers..."
echo ""

# Check if ports are already in use
if lsof -Pi :8000 -sTCP:LISTEN -t >/dev/null ; then
    echo "⚠️  Port 8000 is already in use (backend may already be running)"
    echo "   To stop: pkill -f 'uvicorn.*api.main:app'"
    echo ""
else
    echo "📡 Starting Backend API Server (port 8000)..."
    cd "$(dirname "$0")"
    python -m uvicorn api.main:app --host 0.0.0.0 --port 8000 --reload &
    BACKEND_PID=$!
    echo "   Backend PID: $BACKEND_PID"
    echo "   API URL: http://localhost:8000"
    echo "   API Docs: http://localhost:8000/docs"
    echo ""
fi

if lsof -Pi :3000 -sTCP:LISTEN -t >/dev/null ; then
    echo "⚠️  Port 3000 is already in use (frontend may already be running)"
    echo "   To stop: pkill -f 'vite.*kalshi_demo_v2'"
    echo ""
else
    echo "🌐 Starting Frontend Dev Server (port 3000)..."
    cd ../kalshi_demo_v2/frontend
    npm run dev &
    FRONTEND_PID=$!
    echo "   Frontend PID: $FRONTEND_PID"
    echo "   Frontend URL: http://localhost:3000"
    echo ""
fi

echo "✅ Servers starting..."
echo ""
echo "📋 Access URLs:"
echo "   Frontend: http://localhost:3000"
echo "   Backend API: http://localhost:8000"
echo "   API Docs: http://localhost:8000/docs"
echo ""
echo "🛑 To stop servers:"
echo "   Backend: kill $BACKEND_PID"
echo "   Frontend: kill $FRONTEND_PID"
echo "   Or: pkill -f 'uvicorn.*api.main:app' && pkill -f 'vite.*kalshi_demo_v2'"
echo ""
echo "⏳ Waiting for servers to start..."
sleep 3

# Test backend
echo "🧪 Testing backend..."
if curl -s http://localhost:8000/api > /dev/null 2>&1; then
    echo "   ✅ Backend is responding"
else
    echo "   ⚠️  Backend may not be ready yet"
fi

# Test frontend
echo "🧪 Testing frontend..."
if curl -s http://localhost:3000 > /dev/null 2>&1; then
    echo "   ✅ Frontend is responding"
else
    echo "   ⚠️  Frontend may not be ready yet"
fi

echo ""
echo "🎉 Ready! Open http://localhost:3000 in your browser"









